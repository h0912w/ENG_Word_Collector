from setuptools import setup, find_packages

setup(
    name="eng_word_collector",
    version="1.0.0",
    packages=find_packages(),
    install_requires=[
        "requests>=2.31.0",
        "httpx>=0.27.0",
        "lxml>=5.2.0",
        "pyarrow>=16.0.0",
        "duckdb>=0.10.0",
        "lmdb>=1.4.1",
        "xxhash>=3.4.1",
        "zstandard>=0.22.0",
        "pyyaml>=6.0.1",
        "warcio>=1.7.4",
        "pybloom-live>=4.0.0",
        "tqdm>=4.66.0",
        "click>=8.1.7",
        "python-dateutil>=2.9.0",
    ],
    entry_points={
        "console_scripts": [
            "eng-word-collector=src.main:main",
        ],
    },
    python_requires=">=3.9",
)
