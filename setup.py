from setuptools import find_packages, setup

setup(
    name="rag-platform",
    version="0.2.0",
    package_dir={"": "src"},
    packages=find_packages(where="src"),
    python_requires=">=3.10",
    install_requires=[
        "fastapi>=0.110.0,<1.0.0",
        "uvicorn[standard]>=0.27.0,<1.0.0",
        "pydantic>=2.5.0,<3.0.0",
        "pyyaml>=6.0.1,<7.0.0",
        "PyJWT>=2.8.0,<3.0.0",
        "cryptography>=42.0.0,<46.0.0",
        "mcp>=1.2.0,<2.0.0",
    ],
    entry_points={
        "console_scripts": [
            "rag-citations-mcp=rag_platform.mcp_server:main",
        ]
    },
)
