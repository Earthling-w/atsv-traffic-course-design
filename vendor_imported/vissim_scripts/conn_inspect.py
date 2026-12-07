# -*- coding: utf-8 -*-
import sys
import xml.etree.ElementTree as ET

r = ET.parse(sys.argv[1]).getroot()
for l in r.findall('.//links/link'):
    f = l.find('fromLinkEndPt')
    if f is None:
        continue
    t = l.find('toLinkEndPt')
    pairs = []
    for lane in l.findall('./lanes/lane'):
        fl = [z.get('key') for z in lane.findall('./fromLanes/objectRef')]
        tl = [z.get('key') for z in lane.findall('./toLanes/objectRef')]
        pairs.append((fl, tl))
    print(l.get('no'), l.get('name'), 'from', f.get('link'), f.get('pos'),
          'to', t.get('link'), t.get('pos'), pairs)
