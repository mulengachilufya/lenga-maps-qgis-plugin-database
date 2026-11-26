# SPDX-License-Identifier: GPL-2.0-or-later
"""Register native datasets and supported ZIP members in the current project."""

from pathlib import Path, PurePosixPath
from zipfile import BadZipFile, ZipFile

from qgis.core import QgsProject, QgsProviderRegistry, QgsProviderSublayerDetails


VECTOR = {".gpkg", ".shp", ".geojson", ".json", ".kml", ".gml", ".fgb", ".parquet"}
RASTER = {".tif", ".tiff", ".nc", ".hdf", ".img", ".asc"}


def layer_sources(path):
    suffix = Path(path).suffix.lower()
    if suffix in VECTOR | RASTER:
        return [(path, suffix)]
    if suffix not in {".zip", ".kmz"}:
        return []
    try:
        with ZipFile(path) as archive:
            members = []
            for entry in archive.infolist():
                member = PurePosixPath(entry.filename)
                if (entry.is_dir() or member.is_absolute() or ".." in member.parts
                        or "\\" in entry.filename or "__MACOSX" in member.parts):
                    continue
                kind = member.suffix.lower()
                if kind in VECTOR | RASTER:
                    members.append((f"/vsizip/{{{Path(path).as_posix()}}}/{entry.filename}", kind))
                    if len(members) == 250:
                        break
            return members
    except BadZipFile as error:
        raise ValueError("Invalid ZIP file") from error


def add_layers(path, title):
    project = QgsProject.instance()
    registry = QgsProviderRegistry.instance()
    options = QgsProviderSublayerDetails.LayerOptions(project.transformContext())
    options.loadDefaultStyle = False
    layers = []
    for source, suffix in layer_sources(path):
        provider = registry.providerMetadata("ogr" if suffix in VECTOR else "gdal")
        if provider is None:
            continue
        details = provider.querySublayers(source)
        for detail in details:
            layer = detail.toLayer(options)
            if layer and layer.isValid():
                layer.setName(f"{title} — {layer.name()}" if layer.name() else title)
                layers.append(layer)
    if layers:
        project.addMapLayers(layers)
    return len(layers)
