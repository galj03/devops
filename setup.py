from setuptools import setup, find_namespace_packages

with open('README.md', 'r', encoding='utf-8') as fp:
    long_description = fp.read()

with open('requirements.in', encoding='utf-8') as fp:
    requirements = [line.strip() for line in fp if line.strip()]

setup(
    name='pycinwa',
    version='0.1.0',
    packages=find_namespace_packages(include=['pycin', 'pycin.*', 'pycinwa', 'pycinwa.*']),
    url='https://github.com/galj03/pycinwa',
    license='MIT License',
    author='galj',
    author_email='galjozsi45@gmail.com',
    description='TODO: write description',
    long_description=long_description,
    python_requires='>=3.10',
    install_requires=requirements
)
