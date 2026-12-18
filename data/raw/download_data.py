"""获取 UCI 851 数据。只读取指定成员，两层校验通过后才写入本地。"""

import hashlib
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.request import urlopen
from zipfile import BadZipFile, ZipFile

URL = "https://archive.ics.uci.edu/static/public/851/steel+industry+energy+consumption.zip"
ZIP_SHA256 = "D82D28B33780FF1582507FCF08AE764FF648AF459D58234370C551E62AADEAEF"
CSV_SHA256 = "9B1CEE6F9CB9CD9DF2B95814CA90A9A2FF15B7F5F1FBA0FAE3C643E82072EACC"
CSV_NAME = "Steel_industry_data.csv"


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest().upper()


def download(directory: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    archive = directory / "steel_industry.zip"
    target = directory / CSV_NAME
    valid_zip = archive.is_file() and digest(archive.read_bytes()) == ZIP_SHA256
    valid_csv = target.is_file() and digest(target.read_bytes()) == CSV_SHA256
    if valid_csv and valid_zip:
        print("ZIP 和 CSV 校验通过，跳过下载与解压。")
        return target
    if target.exists() and not valid_csv:
        raise ValueError(f"{target} 与原始数据不符，请先移走本地副本后重试。")

    with TemporaryDirectory(dir=directory) as tmp:
        source = archive
        if not valid_zip:
            source = Path(tmp) / archive.name
            with urlopen(URL, timeout=45) as response:
                payload = response.read()
            if digest(payload) != ZIP_SHA256:
                raise ValueError(f"UCI ZIP SHA-256 不匹配，实际为 {digest(payload)}")
            source.write_bytes(payload)
        if not valid_csv:
            with ZipFile(source) as zf:
                data = zf.read(CSV_NAME)
            if digest(data) != CSV_SHA256:
                raise ValueError("解压后的 CSV SHA-256 不匹配。")
            staged = Path(tmp) / CSV_NAME
            staged.write_bytes(data)
            staged.replace(target)
        if not valid_zip:
            source.replace(archive)
    print(f"校验通过，数据已就绪 {target}")
    return target


if __name__ == "__main__":
    try:
        download(Path(__file__).resolve().parent)
    except (OSError, ValueError, KeyError, BadZipFile) as exc:
        sys.exit(f"获取数据失败。{exc}")
