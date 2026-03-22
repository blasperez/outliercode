from setuptools import setup, find_packages

setup(
    name="outlier-cli",
    version="0.2.1",
    packages=find_packages(),
    python_requires=">=3.10",
    install_requires=["requests>=2.28", "pycryptodome", "pywin32"],
    entry_points={"console_scripts": ["outlier=outlier_cli.main:main"]},
)
