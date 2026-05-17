from setuptools import setup, find_packages
from pathlib import Path

# README ফাইল পড়ার জন্য
readme_path = Path(__file__).parent / "README.md"
try:
    with open(readme_path, "r", encoding="utf-8") as f:
        long_description = f.read()
except FileNotFoundError:
    long_description = "JSON scraper for TamilMV movie magnet links"

requirements = [
    "requests",
]

# মূল setup
setup(
    name="tamilmv-bot",
    version="0.2.1",  
    description="JSON scraper for TamilMV movie magnet links",
    long_description=long_description,
    long_description_content_type="text/markdown",
    author="SudoR2spr",
    author_email="wdzoneleech@gmail.com",
    url="https://github.com/SudoR2spr/1tamilmv_v2_Bot",
    packages=find_packages(),
    install_requires=requirements,
    entry_points={
        "console_scripts": [
            "tamilmv-fetch=tamilmvbot.download:main",
        ],
    },
    classifiers=[
        "Programming Language :: Python :: 3",
        "Programming Language :: Python :: 3.7",
        "Programming Language :: Python :: 3.8",
        "Programming Language :: Python :: 3.9",
        "Programming Language :: Python :: 3.10",
        "Programming Language :: Python :: 3.11",
        "Programming Language :: Python :: 3.12",
        "License :: OSI Approved :: MIT License",
        "Operating System :: OS Independent",
        "Development Status :: 4 - Beta",
        "Intended Audience :: End Users/Desktop",
        "Intended Audience :: Developers",
        "Topic :: Internet",
        "Topic :: Utilities",
        "Natural Language :: English",
    ],
    python_requires='>=3.7',
    keywords="tamilmv movies magnet link scraper json",
    project_urls={
        "Bug Reports": "https://github.com/SudoR2spr/1tamilmv_v2_Bot/issues",
        "Source": "https://github.com/SudoR2spr/1tamilmv_v2_Bot",
    },
    license="MIT",
    platforms=["any"],
)
