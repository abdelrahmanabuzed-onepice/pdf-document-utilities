from setuptools import find_packages, setup

setup(
    name="pdf-document-utilities",
    version="1.1.0",
    package_dir={"": "src"},
    packages=find_packages(where="src"),
    python_requires=">=3.9",
    install_requires=[
        "pypdf>=3.0.0",
        "cryptography>=41.0.0",
        "Pillow>=9.5.0",
    ],
    entry_points={
        "console_scripts": [
            "pdf-tools-cli=pdf_document_utilities.cli:main",
        ]
    },
)
