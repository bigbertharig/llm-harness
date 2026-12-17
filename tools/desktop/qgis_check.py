"""Run under the operator-selected PyQGIS environment. Input is geometry only."""
import json
import sys
from qgis.core import QgsGeometry

geoms = [QgsGeometry.fromWkt(wkt) for wkt in json.load(sys.stdin)]
boxes = [g.boundingBox() for g in geoms]
print(json.dumps({"features": len(geoms), "valid": all(g.isGeosValid() for g in geoms),
                  "bounds": [min(b.xMinimum() for b in boxes), min(b.yMinimum() for b in boxes),
                             max(b.xMaximum() for b in boxes), max(b.yMaximum() for b in boxes)]}))
