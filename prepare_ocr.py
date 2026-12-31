"""Install the pinned Apache-2.0 English Tesseract recognition pack during the kit build."""
import hashlib
from pathlib import Path
import urllib.request

URL='https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/4.1.0/eng.traineddata'
SHA='7d4322bd2a7749724879683fc3912cb542f19906c83bcc1a52132556427170b2'


def main():
    directory=Path('/opt/harness/ocr')
    with urllib.request.urlopen(URL,timeout=120) as conn:
        payload=conn.read(6_000_000)
    if hashlib.sha256(payload).hexdigest()!=SHA:
        raise ValueError('OCR file integrity check failed')
    directory.mkdir(exist_ok=True,parents=True)
    (directory/'eng.traineddata').write_bytes(payload)


if __name__=='__main__':main()
