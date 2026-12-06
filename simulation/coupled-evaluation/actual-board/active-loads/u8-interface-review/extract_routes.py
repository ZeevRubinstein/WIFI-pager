"""Read both frozen KiCad boards, recording actual five-channel U8 connectivity.

Lengths are summed routed centerlines, not an impedance/parasitic extraction.
Never save a KiCad board from this script.
"""
from pathlib import Path
import hashlib
import json
import xml.etree.ElementTree as ET
import pcbnew

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[4]
ED = ROOT / "design-studies/compact-radio/electronics"
netlist = ET.parse(ED / "integrated.net.xml").getroot()
pin_nets = {}
net_nodes = {}
for n in netlist.findall("./nets/net"):
    name = n.attrib["name"]
    net_nodes[name] = [(c.attrib["ref"], c.attrib["pin"]) for c in n.findall("node")]
    pin_nets.update({(ref, pin): name for ref, pin in net_nodes[name]})
channels = [
    ("SCK", 36, "29", "2", "18", "14"),
    ("MOSI", 35, "28", "4", "16", "17"),
    ("CS", 9, "17", "6", "14", "13"),
    ("DC", 10, "18", "8", "12", "15"),
    ("RST", 11, "19", "11", "9", "41"),
]
expected = {}
for label, gpio, u1, a, y, j4 in channels:
    ni, no = "LCD_" + label, "PANEL_" + label
    for ref, pin, net in [("U1",u1,ni),("U8",a,ni),("U8",y,no),("J4",j4,no)]:
        assert pin_nets[ref,pin] == net, (ref,pin,net,pin_nets.get((ref,pin)))
        expected[ref,pin] = net
for pin in ["1", "19", "10", "13", "15", "17"]:
    assert pin_nets["U8",pin] == "GND"
    expected["U8",pin] = "GND"
assert pin_nets["U8","20"] == "LCD_2V8"
expected["U8","20"] = "LCD_2V8"
for pin in ["3","5","7"]:
    assert pin_nets["U8",pin].startswith("unconnected-")
boards = {}
for vendor in ["jlc", "pcbway"]:
    path = ED / ("Pager-Compact-direct-" + vendor + ".kicad_pcb")
    before = hashlib.sha256(path.read_bytes()).hexdigest()
    b = pcbnew.LoadBoard(str(path))
    pads = {(fp.GetReference(), p.GetNumber()): p for fp in b.GetFootprints() for p in fp.Pads() if p.GetNumber()}
    for rp, net in expected.items():
        assert pads[rp].GetNetname() == net, (vendor,rp,net)
    nets = {}
    for label, _, _, _, _, _ in channels:
        for name in ["LCD_"+label, "PANEL_"+label]:
            tracks = [t for t in b.GetTracks() if t.GetNetname() == name]
            segments = [t for t in tracks if not isinstance(t, pcbnew.PCB_VIA)]
            vias = [t for t in tracks if isinstance(t, pcbnew.PCB_VIA)]
            layers = {}
            for t in segments:
                layer = b.GetLayerName(t.GetLayer())
                layers[layer] = layers.get(layer, 0.0) + t.GetLength()/1e6
            nets[name] = dict(centerline_mm=sum(layers.values()), segment_count=len(segments),
                              via_count=len(vias), by_layer_mm=layers,
                              widths_mm=sorted(set(round(t.GetWidth()/1e6,6) for t in segments)),
                              components=net_nodes[name])
    assert hashlib.sha256(path.read_bytes()).hexdigest() == before
    boards[vendor] = dict(path=str(path.relative_to(ROOT)),sha256=before,nets=nets)
result = dict(scope="Native pad/net identity and summed trace centerlines, no SI qualification",
              channels=[dict(signal=l,gpio=g,u1_pin=u,u8_input_pin=a,u8_output_pin=y,j4_pin=j) for l,g,u,a,y,j in channels],
              checked_native_pad_nets_per_board=len(expected),
              lcd_2v8_connections=net_nodes["LCD_2V8"],boards=boards)
(HERE / "routes.json").write_text(json.dumps(result, indent=2)+"\n")
print(json.dumps({vendor:{n:dict(length_mm=round(v['centerline_mm'],3),vias=v['via_count']) for n,v in bd['nets'].items()} for vendor,bd in boards.items()},indent=2))
