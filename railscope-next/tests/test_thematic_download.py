"""Exercise the thematic source ZIP cache without network or optional GIS dependencies."""
from ast import Module, parse
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from urllib.request import Request
from zipfile import BadZipFile, ZipFile, is_zipfile
import io

FILE=Path(__file__).resolve().parents[1]/"pipelines"/"build_thematic_basemaps.py"

class Response(io.BytesIO):
    def __init__(self, body):
        super().__init__(body)
        self.headers={"Content-Length":str(len(body))}

def archive():
    w=io.BytesIO()
    with ZipFile(w,"w") as z:
        z.writestr("map.tif",b"fixture")
    return w.getvalue()

class ThematicDownloadTest(TestCase):
    def setUp(self):
        tmp=TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.zip=Path(tmp.name)/"worldcover.zip"
        self.replies=[]
        self.calls=[]
        extract=lambda n:getattr(n,"name",None) in {"valid_download","download"}
        scope={"Path":Path,"Request":Request,"BadZipFile":BadZipFile,"ZipFile":ZipFile,"is_zipfile":is_zipfile,"urlopen":self.urlopen}
        exec(compile(Module(body=[n for n in parse(FILE.read_text(encoding="utf-8-sig")).body if extract(n)],type_ignores=[]),str(FILE),"exec"),scope)
        self.download=scope["download"]

    def urlopen(self, req, timeout):
        self.calls.append(req.full_url)
        return Response(self.replies.pop(0))

    def test_invalid_cache_retry_and_replace(self):
        self.zip.write_bytes(b"<html>not a file</html>")
        self.replies=[b"network error in an HTTP 200",archive()]
        self.download("https://example.test/data.zip",self.zip)
        self.assertTrue(is_zipfile(self.zip))
        self.assertEqual(len(self.calls),2)

    def test_invalid_response_never_published(self):
        self.replies=[b"not an archive"]*3
        with self.assertRaises(OSError):
            self.download("https://example.test/data.zip",self.zip)
        self.assertFalse(self.zip.exists())
        self.assertEqual(len(self.calls),3)

    def test_valid_existing_cache_reused(self):
        self.zip.write_bytes(archive())
        self.download("https://example.test/data.zip",self.zip)
        self.assertFalse(self.calls)

if __name__=="__main__":
    main()
