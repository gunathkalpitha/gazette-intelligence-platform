import sys
from importlib.metadata import version

import httpx
import bs4
import pymupdf
import pydantic


def main():
    print("=" * 50)
    print("Gazette Intelligence - Environment Check")
    print("=" * 50)

    print(f"Python Version : {sys.version.split()[0]}")
    print(f"HTTPX          : {version('httpx')}")
    print(f"BeautifulSoup  : {version('beautifulsoup4')}")
    print(f"PyMuPDF        : {version('pymupdf')}")
    print(f"Pydantic       : {version('pydantic')}")
    print(f"Pytest         : {version('pytest')}")

    print("=" * 50)
    print("Environment setup successful!")


if __name__ == "__main__":
    main()