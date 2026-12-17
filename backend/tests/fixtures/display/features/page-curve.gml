<?xml version="1.0" encoding="UTF-8"?>
<wfs:FeatureCollection xmlns:wfs="http://www.opengis.net/wfs/2.0" xmlns:gml="http://www.opengis.net/gml/3.2"
    xmlns:bsp="https://example.org/bsp" numberMatched="2" numberReturned="2" timeStamp="2026-12-01T10:00:00Z">
  <wfs:member>
    <bsp:grenzen gml:id="grenzen.1">
      <bsp:name>Bogen A</bsp:name>
      <bsp:geom>
        <gml:Curve srsName="urn:ogc:def:crs:EPSG::2056" gml:id="grenzen.1.geom">
          <gml:segments>
            <gml:LineStringSegment><gml:posList>2500000 1117000 2500100 1117020</gml:posList></gml:LineStringSegment>
            <gml:Arc><gml:posList>2500100 1117020 2500150 1117070 2500200 1117020</gml:posList></gml:Arc>
          </gml:segments>
        </gml:Curve>
      </bsp:geom>
    </bsp:grenzen>
  </wfs:member>
  <wfs:member>
    <bsp:grenzen gml:id="grenzen.2">
      <bsp:name>Linie B</bsp:name>
      <bsp:geom>
        <gml:LineString srsName="urn:ogc:def:crs:EPSG::2056" gml:id="grenzen.2.geom">
          <gml:posList>2500300 1117000 2500500 1117050</gml:posList>
        </gml:LineString>
      </bsp:geom>
    </bsp:grenzen>
  </wfs:member>
</wfs:FeatureCollection>
