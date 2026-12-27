"""Resolve the map from the exact formal release pin; no silent fallback."""
import pathlib,json,hashlib
ROOT=pathlib.Path(__file__).resolve().parents[2]
OLD='data/processed/railscope-next/packs/china-osm-202609-v3'
OLD_SHA='4612b7fcc344fad0ca2c1f6947a33979c7125a78c320640c3ecc27574a7bbfeb'
def digest(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def read(p):return json.loads(p.read_text('utf-8-sig'))
def under(s):
 p=(ROOT/s).resolve();assert p.is_relative_to(ROOT), 'outside RailScope root';return p
def resolve_map(old=False,verify=False):
 if old:
  p=under(OLD);m=read(p/'manifest.json');assert m['snapshot']=='china-osm-202609-v3' and m['files']['canonical.sqlite']==OLD_SHA
  rec={'canonical':p/'canonical.sqlite','snapshot':m['snapshot'],'source_file':m['source_file'],'source':m['source'],'map_data_version':'china-osm-202609-v3','edition_name':'September reference only','sha256':OLD_SHA,'direction_overlay':under('data/processed/railscope-next/research/congjiang-directed-edge-overrides-v1-20261220.sqlite')}
 else:
  pin=read(ROOT/'RailScope-Formal-Release.json');f=under(pin['mapCompatibilityReceipt']);assert digest(f).lower()==pin['mapCompatibilityReceiptSha256'].lower(),'formal map receipt digest mismatch'
  z=read(f);p=under(pin['mapPackRoot'])/pin['snapshot'];assert p.parent==pathlib.Path(z['pack_root']).resolve() and z['logical_snapshot']==pin['snapshot'];m=read(p/'manifest.json');assert digest(p/'manifest.json')==z['manifest_sha'] and m['files']['canonical.sqlite']==z['canonical_sha'];assert z['map_data_version']==pin['mapDataVersion']==m['map_data_version'] and z['name']==pin['mapEditionName'];assert z['scope']==pin['snapshot']+':'+z['canonical_sha']
  overlay=pathlib.Path(z['sidecars']['congjiang-directed-edge-overrides-v1-20261220.sqlite']['file']).resolve();assert overlay.is_relative_to(ROOT) and digest(overlay)==z['sidecars']['congjiang-directed-edge-overrides-v1-20261220.sqlite']['sha256']
  rec={'canonical':p/'canonical.sqlite','snapshot':m['snapshot'],'source_file':m['source_file'],'source':m['source'],'map_data_version':z['map_data_version'],'edition_name':z['name'],'sha256':z['canonical_sha'],'direction_overlay':overlay}
 if verify:assert digest(rec['canonical'])==rec['sha256'],'canonical checksum mismatch'
 return rec
