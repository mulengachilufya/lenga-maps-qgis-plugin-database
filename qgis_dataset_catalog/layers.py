# SPDX-License-Identifier: GPL-2.0-or-later
"""Register native datasets and supported ZIP members in the current project."""

import re
from pathlib import Path, PurePosixPath
from zipfile import BadZipFile, ZipFile

from qgis.PyQt.QtGui import QColor
from qgis.core import (
    QgsPalettedRasterRenderer, QgsProject, QgsProviderRegistry,
    QgsProviderSublayerDetails, QgsRasterLayer,
)


VECTOR = {".gpkg", ".shp", ".geojson", ".json", ".kml", ".gml", ".fgb", ".parquet"}
RASTER = {".tif", ".tiff", ".nc", ".hdf", ".img", ".asc"}
BOUNDARY_VARIANT = re.compile(r"^(geoboundaries[-_][a-z0-9-]+[-_]adm[0-9]+)([_-]simplified)?$", re.IGNORECASE)


def layer_sources(path):
    suffix = Path(path).suffix.lower()
    if suffix in VECTOR | RASTER:
        return [(path, suffix)]
    if suffix not in {".zip", ".kmz"}:
        return []
    try:
        with ZipFile(path) as archive:
            members = []
            boundary_variants = {}
            for entry in archive.infolist():
                member = PurePosixPath(entry.filename)
                if (entry.is_dir() or member.is_absolute() or ".." in member.parts
                        or "\\" in entry.filename or "__MACOSX" in member.parts):
                    continue
                kind = member.suffix.lower()
                if kind not in VECTOR | RASTER or member.name.casefold().endswith("-metadata.json"):
                    continue
                source = (f"/vsizip/{Path(path).as_posix()}/{entry.filename}", kind)
                variant = BOUNDARY_VARIANT.fullmatch(member.stem)
                if variant and kind in {".shp", ".geojson", ".kml"}:
                    # geoBoundaries archives can contain equivalent Shapefile and GeoJSON
                    # copies, plus simplified versions of the same boundary.
                    group = (member.parent, variant[1].casefold())
                    priority = (variant[2] is None, kind == ".geojson", kind == ".shp")
                    previous = boundary_variants.get(group)
                    if previous is None or priority > previous[0]:
                        boundary_variants[group] = (priority, source)
                else:
                    members.append(source)
            boundaries = [source for _, source in boundary_variants.values()]
            return (boundaries + members)[:250]
    except BadZipFile as error:
        raise ValueError("Invalid ZIP file") from error


def add_layers(path, title, legend=None):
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
        if not details and source.startswith("/vsizip/"):
            # Braces mark the archive when a folder name also ends in ".zip". Rasters do not open with them.
            archive = Path(path).as_posix()
            details = provider.querySublayers(source.replace(archive, f"{{{archive}}}", 1))
        for detail in details:
            layer = detail.toLayer(options)
            if layer and layer.isValid():
                layer.setName(f"{title} — {layer.name()}" if layer.name() else title)
                layers.append(layer)
    if legend:
        classes = [
            QgsPalettedRasterRenderer.Class(item["value"], QColor(item["color"]), item["label"])
            for item in legend
        ]
        for layer in layers:
            if isinstance(layer, QgsRasterLayer) and layer.bandCount() == 1:
                layer.setRenderer(QgsPalettedRasterRenderer(layer.dataProvider(), 1, classes))
    if len(layers) == 1:
        project.addMapLayer(layers[0])
    elif layers:
        project.addMapLayers(layers, False)
        group = project.layerTreeRoot().insertGroup(0, title)
        for index, layer in enumerate(layers):
            node = group.addLayer(layer)
            if len(layers) > 8:
                node.setItemVisibilityChecked(index == 0)
        group.setExpanded(False)
    return len(layers)
