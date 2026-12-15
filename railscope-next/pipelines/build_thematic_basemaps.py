"""Build RailScope's regional thematic assets from the published source files."""
from __future__ import annotations

import argparse
import csv
import io
import json
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.request import Request, urlopen
from zipfile import BadZipFile, ZipFile

import numpy as np
from PIL import Image
import rasterio
from rasterio.enums import Resampling
from rasterio.transform import from_bounds
from rasterio.warp import reproject, transform_bounds
from pyproj import Transformer
import shapefile
from shapely import clip_by_rect, make_valid
from shapely.geometry import Polygon, box, mapping, shape
import xlrd

BOUNDS = (72.0, 16.0, 137.0, 56.0)
POPULATION = ((1, "#f3e7b1"), (10, "#f6c86a"), (100, "#ed9146"),
              (1000, "#ce4c41"), (5000, "#84336c"))
BUILT = ((0.01, "#f5d4af"), (0.10, "#f0a66c"), (0.30, "#d7594b"), (0.60, "#941f45"))
JRC = "https://jeodpp.jrc.ec.europa.eu/ftp/jrc-opendata/GHSL"
GLOTTOLOG = "https://raw.githubusercontent.com/glottolog/glottolog-cldf/master/cldf"
NBS = "https://www.stats.gov.cn/sj/pcsj/rkpc/7rp/zk/html/A0104.xls"
GEOBOUNDARIES = "https://www.geoboundaries.org/api/current/gbOpen/CHN/ADM1/"
HYDRO = "https://data.hydrosheds.org/file"
SOURCE_URLS = {
    "hydro_rivers.zip": f"{HYDRO}/HydroRIVERS/HydroRIVERS_v10_as_shp.zip",
    "hydro_basins.zip": f"{HYDRO}/HydroBASINS/standard/hybas_as_lev01-12_v1c.zip",
    "glot_languages.csv": f"{GLOTTOLOG}/languages.csv",
    "glot_values.csv": f"{GLOTTOLOG}/values.csv",
    "ethnicity2020.xls": NBS,
}
YEARS = (1990, 2000, 2010, 2020)

PROVINCES = (
    "北京", "天津", "河北", "山西", "内蒙古", "辽宁", "吉林", "黑龙江", "上海", "江苏", "浙江",
    "安徽", "福建", "江西", "山东", "河南", "湖北", "湖南", "广东", "广西", "海南", "重庆",
    "四川", "贵州", "云南", "西藏", "陕西", "甘肃", "青海", "宁夏", "新疆",
)
ROMANIZED = dict(zip((
    "Beijing", "Tianjin", "Hebei", "Shanxi", "Inner Mongol", "Liaoning", "Jilin", "Heilongjiang", "Shanghai",
    "Jiangsu", "Zhejiang", "Anhui", "Fujian", "Jiangxi", "Shandong", "Henan", "Hubei", "Hunan",
    "Guangdong", "Guangxi", "Hainan", "Chongqing", "Sichuan", "Guizhou", "Yunnan", "Xizang", "Shaanxi",
    "Gansu", "Qinghai", "Ningxia", "Xinjiang",
), PROVINCES))
ROMANIZED.update({"Guangzhou": "广东", "Tibet": "西藏", "Ningxia Ningxia": "宁夏", "Inner Mongolia": "内蒙古"})
DIALECT_TRANSLATIONS = {
    "Mandarin Chinese": "官话", "Wu Chinese": "吴语", "Yue Chinese": "粤语", "Jinyu Chinese": "晋语",
    "Hakka Chinese": "客家话", "Gan Chinese": "赣语", "Xiang Chinese": "湘语", "Huizhou Chinese": "徽语",
    "Min Nan Chinese": "闽南语", "Min Dong Chinese": "闽东语", "Min Bei Chinese": "闽北语",
    "Min Zhong Chinese": "闽中语", "Puxian Min Chinese": "莆仙话", "Pinghua Chinese": "平话",
}


def write_json(path, document):
    temporary = path.with_suffix(path.suffix + ".part")
    temporary.write_text(json.dumps(document, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    temporary.replace(path)


def collection(path, features, **metadata):
    if not features:
        raise ValueError(f"{path.name}: no source features")
    write_json(path, {"type": "FeatureCollection", "features": features, **metadata})


def feature(geometry, **properties):
    return {"type": "Feature", "geometry": geometry, "properties": properties}


def round_coordinates(coordinates):
    if isinstance(coordinates[0], (int, float)):
        return tuple(round(value, 5) for value in coordinates)
    return [round_coordinates(part) for part in coordinates]


def valid_download(path, archive):
    if not path.is_file() or not path.stat().st_size:
        return False
    if archive:
        try:
            with ZipFile(path) as data:
                return any(not entry.is_dir() for entry in data.infolist())
        except (BadZipFile, OSError):
            return False
    return True


def download(url, destination):
    archive = destination.suffix.lower() == ".zip"
    if valid_download(destination, archive):
        return
    from shutil import copyfileobj
    partial = destination.with_suffix(destination.suffix + ".download")
    for attempt in range(3):
        try:
            request_url = url + f"?download={attempt + 1}" if attempt and "jeodpp.jrc.ec.europa.eu" in url else url
            with urlopen(Request(request_url, headers={"User-Agent": "RailScope thematic data builder"}), timeout=45) as response:
                expected = response.headers.get("Content-Length")
                with partial.open("wb") as target:
                    copyfileobj(response, target)
            if expected and partial.stat().st_size != int(expected):
                raise OSError(f"Incomplete download for {destination.name}")
            if not valid_download(partial, archive):
                raise OSError(f"Invalid archive or empty download for {destination.name}")
            partial.replace(destination)
            return
        except OSError:
            if attempt == 2:
                raise


def read_shapefile(archive, member_hint):
    # Open only the three components of the selected source layer.
    with ZipFile(archive) as source:
        stem = next(n[:-4] for n in source.namelist() if n.endswith(".shp") and member_hint in n)
        return shapefile.Reader(**{suffix: io.BytesIO(source.read(stem + "." + suffix))
                                   for suffix in ("shp", "shx", "dbf")})


def water_layers(sources, out):
    layout = (("hydro_basins.zip", "lev04", "basins", ("HYBAS_ID", "PFAF_ID"), 0.025),
              ("hydro_rivers.zip", "v10_as", "rivers", ("HYRIV_ID", "ORD_STRA"), 0.016))
    for filename, hint, layer, fields, tolerance in layout:
        features = []
        with read_shapefile(sources / filename, hint) as reader:
            for record in reader.iterShapeRecords(fields=list(fields), bbox=BOUNDS):
                if layer == "rivers" and record.record["ORD_STRA"] < 5:
                    continue
                geometry = shape(record.shape.__geo_interface__)
                geometry = clip_by_rect(geometry, *BOUNDS).simplify(tolerance, preserve_topology=True)
                if geometry.is_empty or geometry.geom_type not in ("Polygon", "MultiPolygon", "LineString", "MultiLineString"):
                    continue
                properties = ({"name": f"流域 {record.record['PFAF_ID']}", "code": record.record["HYBAS_ID"]}
                              if layer == "basins" else
                              {"name": "HydroRIVERS 河段", "code": record.record["HYRIV_ID"],
                               "order": record.record["ORD_STRA"]})
                encoded = mapping(geometry)
                encoded["coordinates"] = round_coordinates(encoded["coordinates"])
                features.append(feature(encoded, **properties))
        collection(out / f"{layer}.geojson", features, source="HydroSHEDS", bounds=BOUNDS)
        print(layer, len(features), flush=True)


def ghsl_catalog(folder, product, year, fetch):
    name = f"GHS_{product}_E{year}_GLOBE_R2023A_54009_1000"
    address = f"{JRC}/GHS_{product}_GLOBE_R2023A/{name}/V1-0/tiles/"
    index = folder / f"{name}.html"
    if fetch:
        download(address, index)
    links = sorted(set(re.findall(r'href="([\w]+_R(\d+)_C(\d+)\.zip)"', index.read_text(encoding="utf-8"))))
    west, south, east, north = BOUNDS
    lons = np.linspace(west, east, 100)
    lats = np.linspace(south, north, 100)
    projector = Transformer.from_crs("EPSG:4326", "ESRI:54009", always_xy=True)
    outline = [(x, south) for x in lons] + [(east, y) for y in lats]
    outline += [(x, north) for x in lons[::-1]] + [(west, y) for y in lats[::-1]]
    area = Polygon([projector.transform(x, y) for x, y in outline])
    selected = []
    for filename, row, column in links:
        # GHSL 1 km Mollweide tile grid. Ocean-only tiles are absent from the source index.
        left = -18_041_000 + (int(column) - 1) * 1_000_000
        top = 9_000_000 - (int(row) - 1) * 1_000_000
        tile = box(left, top - 1_000_000, left + 1_000_000, top)
        if tile.intersects(area):
            selected.append((address + filename, folder / filename))
    if not selected:
        raise ValueError(f"No GHSL tiles match the map bounds in {index.name}")
    return selected


def write_raster(archives, destination, product):
    width, height = 1536, 1180
    crs = "EPSG:3857"
    transform = from_bounds(*transform_bounds("EPSG:4326", crs, *BOUNDS), width, height)
    values = np.zeros((height, width), dtype="float32")
    tile_values = np.zeros_like(values)
    for archive in archives:
        with ZipFile(archive) as source:
            tif = next(name for name in source.namelist() if name.lower().endswith(".tif"))
        with rasterio.open(f"zip://{archive.resolve().as_posix()}!{tif}") as src:
            reproject(rasterio.band(src, 1), tile_values, dst_transform=transform, dst_crs=crs,
                      dst_nodata=0, resampling=Resampling.nearest, num_threads=2)
        np.maximum(values, tile_values, out=values)
    if product == "urban":
        # The source stores square metres of built-up surface per 1 km equal-area cell.
        values *= 1 / 1_000_000
    rgba = np.zeros((height, width, 4), dtype=np.uint8)
    for threshold, color in POPULATION if product == "pop" else BUILT:
        rgb = tuple(bytes.fromhex(color[1:]))
        rgba[values >= threshold] = (*rgb, 255)
    if not rgba[:, :, 3].any():
        raise ValueError(f"{destination.name}: all output pixels empty")
    temporary = destination.with_suffix(".png.part")
    Image.fromarray(rgba).save(temporary, format="PNG", optimize=True)
    temporary.replace(destination)
    print(destination.name, np.count_nonzero(rgba[:, :, 3]), flush=True)


def build_ghsl(sources, out, chosen, fetch):
    folder = sources / "ghsl-tiles"
    folder.mkdir(exist_ok=True)
    periods = [("POP", 2020, "population-2020.png", "pop")] if "population" in chosen else []
    if "urban" in chosen:
        periods.extend(("BUILT_S", year, f"urban-{year}.png", "urban") for year in YEARS)
    with ThreadPoolExecutor(max_workers=10) as pool:
        catalogs = [pool.submit(ghsl_catalog, folder, product, year, fetch) for product, year, _, _ in periods]
        plans = [job.result() for job in catalogs]
        if fetch:
            tasks = [pool.submit(download, url, path) for plan in plans for url, path in plan]
            for task in tasks:
                task.result()
    with ThreadPoolExecutor(max_workers=2) as pool:
        tasks = [pool.submit(write_raster, [path for _, path in plan], out / file, product)
                 for plan, (_, _, file, product) in zip(plans, periods)]
        for task in tasks:
            task.result()


def dialects(sources, out):
    with (sources / "glot_languages.csv").open(encoding="utf-8", newline="") as file:
        languages = {row["ID"]: row for row in csv.DictReader(file)}
    features = []
    seen = set()
    with (sources / "glot_values.csv").open(encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            path = row["Value"].split("/")
            if row["Parameter_ID"] != "classification" or "sini1245" not in path:
                continue
            lang = languages[row["Language_ID"]]
            key = lang["ID"]
            if key in seen or lang["Level"] not in ("dialect", "language"):
                continue
            try:
                x, y = float(lang["Longitude"]), float(lang["Latitude"])
            except ValueError:
                continue
            if not (BOUNDS[0] <= x <= BOUNDS[2] and BOUNDS[1] <= y <= BOUNDS[3]):
                continue
            seen.add(key)
            name = lang["Name"]
            parent = next((languages[id]["Name"] for id in reversed(path)
                           if id in languages and languages[id]["Level"] == "language"), "")
            features.append(feature({"type": "Point", "coordinates": [x, y]},
                                    name=DIALECT_TRANSLATIONS.get(name, name), original=name,
                                    group=DIALECT_TRANSLATIONS.get(parent, parent), level=lang["Level"], code=key,
                                    url=f"https://glottolog.org/resource/languoid/id/{key}"))
    collection(out / "dialects.geojson", features, source="Glottolog CLDF")
    print("dialects", len(features), flush=True)


def ethnicity(sources, out):
    boundary_file = sources / "provinces.geojson"
    if not boundary_file.is_file():
        with urlopen(GEOBOUNDARIES, timeout=30) as response:
            boundary_url = json.load(response)["simplifiedGeometryGeoJSON"]
        download(boundary_url, boundary_file)
    sheet = xlrd.open_workbook(sources / "ethnicity2020.xls").sheet_by_index(0)
    normalize = lambda text: "".join(str(text).split())
    groups = [normalize(sheet.cell_value(3, index)) for index in range(4, 172, 3)]
    if len(groups) != 56 or len(set(groups)) != 56 or groups[0] != "汉族":
        raise ValueError("Unexpected layout in census table 1-4")
    data = {}
    for row in range(5, sheet.nrows):
        province = normalize(sheet.cell_value(row, 0))
        if province not in PROVINCES:
            continue
        total = int(sheet.cell_value(row, 1))
        counts = {group: int(sheet.cell_value(row, 4 + 3 * i) or 0) for i, group in enumerate(groups)}
        if province in data or total <= 0 or any(count < 0 for count in counts.values()) or sum(counts.values()) > total:
            raise ValueError(f"Invalid census totals for {province}")
        counts["少数民族合计"] = sum(counts[group] for group in groups[1:])
        data[province] = (total, counts)
    features = []
    for boundary in json.loads(boundary_file.read_text(encoding="utf8"))["features"]:
        raw = boundary["properties"]["shapeName"]
        prefix = max((name for name in ROMANIZED if raw.startswith(name + " ") or raw == name), key=len, default="")
        province = ROMANIZED.get(prefix)
        if province not in data:
            continue
        total, counts = data[province]
        geometry = make_valid(shape(boundary["geometry"])).simplify(0.018, preserve_topology=True)
        if geometry.geom_type not in ("Polygon", "MultiPolygon"):
            raise ValueError(f"Unexpected boundary geometry for {province}")
        if province == "广东" and not (109 < geometry.centroid.x < 118 and 19 < geometry.centroid.y < 26):
            raise ValueError("Guangdong boundary does not match its source alias")
        features.append(feature(mapping(geometry), name=province, total=total, counts=counts, year=2020))
    if set(data) != set(PROVINCES) or sorted(item["properties"]["name"] for item in features) != sorted(PROVINCES):
        raise ValueError("Not all 31 provincial census rows have a unique boundary")
    collection(out / "ethnicity.geojson", features, source=NBS, boundaries=GEOBOUNDARIES,
               options=["少数民族合计", *groups])
    print("ethnicity", len(features), "provinces", len(groups), "groups", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sources", type=Path, required=True, help="Download cache containing the published source files")
    parser.add_argument("--out", type=Path, required=True, help="RailScope themes directory beside packs")
    parser.add_argument("--download", action="store_true", help="Fetch missing official sources before building")
    parser.add_argument("--only", nargs="+", choices=["water", "population", "urban", "dialects", "ethnicity"])
    args = parser.parse_args()
    args.sources.mkdir(parents=True, exist_ok=True)
    args.out.mkdir(parents=True, exist_ok=True)
    chosen = args.only or ["water", "population", "urban", "dialects", "ethnicity"]
    prefixes = {"water": ("hydro_",), "population": (), "urban": (),
                "dialects": ("glot_",), "ethnicity": ("ethnicity",)}
    if args.download:
        with ThreadPoolExecutor(max_workers=4) as pool:
            tasks = [pool.submit(download, url, args.sources / name) for name, url in SOURCE_URLS.items()
                     if any(name.startswith(prefixes[layer]) for layer in chosen)]
            for task in tasks:
                task.result()
    if "population" in chosen or "urban" in chosen:
        build_ghsl(args.sources, args.out, chosen, args.download)
    for layer in chosen:
        if layer == "water":
            water_layers(args.sources, args.out)
        elif layer == "dialects":
            dialects(args.sources, args.out)
        elif layer == "ethnicity":
            ethnicity(args.sources, args.out)


if __name__ == "__main__":
    main()
