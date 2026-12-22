"""
Generic OpenCASCADE (OCP) B-Rep STEP analyzer.
Extracts Macro (assembly), Meso (part), and Micro (feature) geometry and logs every
engineering & drafting decision with explicit provenance:
  - EXTRACTED_BREP: measured directly from the 3D STEP solid topology
  - DERIVED_RULE:   computed via ASME Y14.5 / ISO drafting & geometry rules
  - PROPOSED_ASSUMED: nominal aerospace spec suggested where STEP lacks metadata
"""

import math
import os
import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from OCP.STEPControl import STEPControl_Reader
from OCP.TopExp import TopExp_Explorer
from OCP.TopAbs import TopAbs_SOLID, TopAbs_FACE, TopAbs_EDGE
from OCP.TopoDS import TopoDS
from OCP.Bnd import Bnd_Box
from OCP.BRepBndLib import BRepBndLib
from OCP.BRepGProp import BRepGProp
from OCP.GProp import GProp_GProps
from OCP.BRepAdaptor import BRepAdaptor_Surface
from OCP.GeomAbs import (
    GeomAbs_Plane,
    GeomAbs_Cylinder,
    GeomAbs_Cone,
    GeomAbs_Sphere,
    GeomAbs_Torus,
    GeomAbs_BSplineSurface,
)

COTS_PATTERNS = re.compile(
    r"(^|\b|_|-)(NAS\d+|MS\d+|AN\d+|AS\d+|ISO\s?\d+|DIN\s?\d+|BOLT|SCREW|SHCS|BHCS|CSK|NUT|WASHER|RIVET|FASTENER)(\b|_|-|$)",
    re.IGNORECASE,
)

# Material heuristic map: (keyword_regex, spec_name, density_g_cm3, finish, default_ra_um)
MATERIAL_HEURISTICS = [
    (r"bushing|bronze|bearing", "C93200 BEARING BRONZE (SAE 660)", 8.83, "AS MACHINED, NO BURRS", 0.8),
    (r"collar|pin|shaft|spacer|gear|clevis|lug|yoke", "4140 ALLOY STEEL / AMS 6382", 7.85, "BLACK OXIDE / MIL-DTL-13924", 1.6),
    (r"bolt|screw|shcs|nut|washer|nas1352", "A286 CRES / PASSIVATED", 7.92, "PASSIVATE / AMS 2700", 1.6),
    (r"flange|housing|cap|bracket|cover|body|frame|base|block|rib|manifold", "6061-T6 ALUM / AMS-QQ-A-250/11", 2.70, "ANODIZE TYPE II, CLEAR (MIL-A-8625)", 3.2),
]

DEFAULT_MATERIAL = ("6061-T6 ALUM / AMS-QQ-A-250/11", 2.70, "ANODIZE TYPE II, CLEAR", 3.2)


@dataclass
class CylinderFeature:
    feature_id: str
    part_number: str
    diameter: float
    radius: float
    axis: Tuple[float, float, float]  # normalized, canonical sign
    axis_label: str  # 'X', 'Y', 'Z', or 'OBLIQUE'
    location: Tuple[float, float, float]
    span_bbox: Tuple[float, float, float, float, float, float]
    axial_length: float
    is_internal: bool  # heuristic via face orientation vs axis (True=hole/bore, False=OD/boss)
    feature_class: str  # BORE, HOLE, OUTER_CYL, THREAD_CANDIDATE, SLOT_ARC
    suggested_callout: str
    suggested_ra: float
    area: float


@dataclass
class PlaneFeature:
    feature_id: str
    part_number: str
    normal_label: str  # 'X', 'Y', 'Z', or 'OBLIQUE'
    normal: Tuple[float, float, float]
    coord: float
    area: float
    is_extreme: bool
    is_datum_candidate: bool


@dataclass
class PartInfo:
    item_no: int
    solid_indices: List[int]
    part_number: str
    description: str
    raw_name: str
    qty: int
    is_cots: bool
    bbox: Tuple[float, float, float, float, float, float]
    dims: Tuple[float, float, float]  # (L_x, W_y, H_z)
    volume_mm3: float
    surface_area_mm2: float
    com: Tuple[float, float, float]
    num_faces: int
    num_edges: int
    cyl_faces: int
    plane_faces: int
    other_faces: int
    part_class: str  # 'AXISYMMETRIC', 'PRISMATIC', 'HARDWARE'
    primary_axis: str  # 'X', 'Y', 'Z'
    material_spec: str
    density_g_cm3: float
    est_mass_kg: float
    finish_spec: str
    default_ra: float
    sheet_number: Optional[int]  # None if COTS
    sheet_scale: str
    view_strategy: str
    cylinders: List[CylinderFeature] = field(default_factory=list)
    planes: List[PlaneFeature] = field(default_factory=list)
    planes_x: List[float] = field(default_factory=list)
    planes_y: List[float] = field(default_factory=list)
    planes_z: List[float] = field(default_factory=list)
    datums: List[Dict] = field(default_factory=list)
    gdt_controls: List[Dict] = field(default_factory=list)


@dataclass
class MatingFit:
    fit_id: str
    part_a: str
    part_b: str
    axis_label: str
    axis_center: Tuple[float, float, float]
    dia_a: float
    dia_b: float
    nominal_clearance: float  # abs(outer - inner)
    fit_type: str  # CLEARANCE, TRANSITION, INTERFERENCE, FASTENER_CLEARANCE, COAXIAL_MATCH
    recommended_iso_fit: str
    rationale: str


@dataclass
class DecisionRecord:
    decision_id: str
    level: str  # MACRO, MESO, MICRO
    scope: str  # Assembly or Part Number / Sheet
    category: str
    decision: str
    evidence: str
    standard_basis: str
    provenance: str  # EXTRACTED_BREP, DERIVED_RULE, PROPOSED_ASSUMED


@dataclass
class AssemblyAnalysis:
    step_path: str
    assembly_id: str
    assembly_title: str
    raw_assembly_name: str
    total_solids: int
    unique_parts: int
    custom_parts_count: int
    cots_parts_count: int
    total_sheets: int
    overall_bbox: Tuple[float, float, float, float, float, float]
    overall_dims: Tuple[float, float, float]
    total_volume_mm3: float
    total_est_mass_kg: float
    assembly_scale: str
    parts: List[PartInfo]
    solids: list  # raw OCP TopoDS_Solid list
    compound_shape: object
    mating_fits: List[MatingFit]
    decisions: List[DecisionRecord]
    standard: str = "ASME"
    qa_checks: List[Dict] = field(default_factory=list)


def _bbox(shape) -> Tuple[float, float, float, float, float, float]:
    b = Bnd_Box()
    BRepBndLib.AddOptimal_s(shape, b)
    c0, c1 = b.CornerMin(), b.CornerMax()
    return c0.X(), c0.Y(), c0.Z(), c1.X(), c1.Y(), c1.Z()


def _canon_dir(dx: float, dy: float, dz: float) -> Tuple[float, float, float]:
    mag = math.sqrt(dx * dx + dy * dy + dz * dz) or 1.0
    dx, dy, dz = dx / mag, dy / mag, dz / mag
    for val in (dx, dy, dz):
        if abs(val) > 1e-4:
            if val < 0:
                dx, dy, dz = -dx, -dy, -dz
            break
    return (round(dx, 4), round(dy, 4), round(dz, 4))


def _axis_label(d: Tuple[float, float, float]) -> str:
    ax, ay, az = abs(d[0]), abs(d[1]), abs(d[2])
    if ax > 0.96:
        return "X"
    if ay > 0.96:
        return "Y"
    if az > 0.96:
        return "Z"
    return "OBLIQUE"


def _parse_step_products(step_path: str) -> List[str]:
    """Extract ordered PRODUCT('name', ...) entries from the ISO-10303-21 STEP file text."""
    with open(step_path, "r", errors="ignore") as f:
        text = f.read()
    # Match PRODUCT('name',...) allowing multi-line formatting
    matches = re.findall(r"PRODUCT\(\s*'([^']*)'", text)
    return [m.strip() for m in matches if m.strip()]


def _split_part_name(raw_name: str, fallback_idx: int) -> Tuple[str, str]:
    """Split strings like '1001-PBH-01_Base_Housing' into ('1001-PBH-01', 'BASE HOUSING')."""
    clean = re.sub(r"_\d+$", "", raw_name) if re.search(r"(bolt|nut|screw|washer)_\d+$", raw_name, re.I) else raw_name
    # Handle part number + underscore + description
    m = re.match(r"^([A-Za-z0-9]+(?:-[A-Za-z0-9]+)+)[_\s]+(.+)$", clean)
    if m:
        pn = m.group(1).strip().upper()
        desc = m.group(2).replace("_", " ").strip().upper()
        return pn, desc
    parts = clean.split("_", 1)
    if len(parts) == 2 and any(ch.isdigit() for ch in parts[0]):
        return parts[0].upper(), parts[1].replace("_", " ").strip().upper()
    return f"PART-{fallback_idx:02d}", clean.replace("_", " ").strip().upper()


def _infer_material(name_text: str) -> Tuple[str, float, str, float]:
    for pat, spec, dens, fin, ra in MATERIAL_HEURISTICS:
        if re.search(pat, name_text, re.IGNORECASE):
            return spec, dens, fin, ra
    return DEFAULT_MATERIAL


def _choose_standard_scale(max_w_mm: float, max_h_mm: float, avail_w: float, avail_h: float) -> str:
    """Pick the largest clean engineering scale ratio fitting inside the view area."""
    candidates = [5.0, 4.0, 3.0, 2.5, 2.0, 1.5, 1.25, 1.0, 0.85, 0.75, 0.5, 0.4, 0.25, 0.2, 0.1, 0.05]
    for s in candidates:
        if max_w_mm * s <= avail_w and max_h_mm * s <= avail_h:
            if abs(s - round(s)) < 1e-6 and s >= 1.0:
                return f"{int(round(s))}:1"
            if s < 1.0 and abs((1.0 / s) - round(1.0 / s)) < 0.02:
                return f"1:{int(round(1.0 / s))}"
            return f"{s:g}:1"
    raw = min(avail_w / max(max_w_mm, 1.0), avail_h / max(max_h_mm, 1.0))
    return f"{max(raw, 0.01):.2f}:1"


def parse_scale_factor(scale_str: str) -> float:
    a, b = scale_str.split(":")
    return float(a) / float(b)


def _extract_solid_features(solid, part_number: str) -> Dict:
    gp_vol = GProp_GProps()
    BRepGProp.VolumeProperties_s(solid, gp_vol)
    vol = abs(gp_vol.Mass())
    c = gp_vol.CentreOfMass()
    com = (round(c.X(), 3), round(c.Y(), 3), round(c.Z(), 3))

    gp_area = GProp_GProps()
    BRepGProp.SurfaceProperties_s(solid, gp_area)
    area = abs(gp_area.Mass())

    sbox = _bbox(solid)
    num_faces = num_edges = 0
    cyl_faces = plane_faces = other_faces = 0

    edge_exp = TopExp_Explorer(solid, TopAbs_EDGE)
    while edge_exp.More():
        num_edges += 1
        edge_exp.Next()

    # Merge split cylindrical faces sharing same (dia, axis, location)
    cyl_map: Dict[tuple, dict] = {}
    plane_list: List[PlaneFeature] = []
    px_map: Dict[float, float] = {}
    py_map: Dict[float, float] = {}
    pz_map: Dict[float, float] = {}

    fexp = TopExp_Explorer(solid, TopAbs_FACE)
    while fexp.More():
        num_faces += 1
        face = TopoDS.Face(fexp.Current())
        fgp = GProp_GProps()
        BRepGProp.SurfaceProperties_s(face, fgp)
        farea = abs(fgp.Mass())
        fcom = fgp.CentreOfMass()
        surf = BRepAdaptor_Surface(face)
        stype = surf.GetType()

        if stype == GeomAbs_Cylinder:
            cyl_faces += 1
            cyl = surf.Cylinder()
            r = cyl.Radius()
            dia = round(r * 2.0, 3)
            ad = cyl.Axis().Direction()
            cd = _canon_dir(ad.X(), ad.Y(), ad.Z())
            albl = _axis_label(cd)
            loc = cyl.Location()
            fb = _bbox(face)

            # Determine canonical axis anchor (projected onto plane perpendicular to axis)
            if albl == "X":
                key = (round(dia, 2), albl, round(loc.Y(), 1), round(loc.Z(), 1))
                axial_len = fb[3] - fb[0]
            elif albl == "Y":
                key = (round(dia, 2), albl, round(loc.X(), 1), round(loc.Z(), 1))
                axial_len = fb[4] - fb[1]
            elif albl == "Z":
                key = (round(dia, 2), albl, round(loc.X(), 1), round(loc.Y(), 1))
                axial_len = fb[5] - fb[2]
            else:
                key = (round(dia, 2), albl, round(loc.X(), 1), round(loc.Y(), 1), round(loc.Z(), 1))
                axial_len = max(fb[3] - fb[0], fb[4] - fb[1], fb[5] - fb[2])

            # Check normal vs radial vector to classify internal hole/bore vs external cylinder
            try:
                u = (surf.FirstUParameter() + surf.LastUParameter()) * 0.5
                v = (surf.FirstVParameter() + surf.LastVParameter()) * 0.5
                p_mid = surf.Value(u, v)
                # radial vector from axis to p_mid
                dx, dy, dz = p_mid.X() - loc.X(), p_mid.Y() - loc.Y(), p_mid.Z() - loc.Z()
                dot_a = dx * cd[0] + dy * cd[1] + dz * cd[2]
                rx, ry, rz = dx - dot_a * cd[0], dy - dot_a * cd[1], dz - dot_a * cd[2]
                # If distance from solid COM isn't reliable for hollow cylinders, use face orientation
                is_reversed = str(face.Orientation()) == "TopAbs_Orientation.TopAbs_REVERSED"
                is_internal = is_reversed
            except Exception:
                is_internal = True

            if key not in cyl_map:
                cyl_map[key] = {
                    "dia": dia,
                    "r": r,
                    "axis": cd,
                    "albl": albl,
                    "loc": (round(loc.X(), 2), round(loc.Y(), 2), round(loc.Z(), 2)),
                    "fb": list(fb),
                    "area": farea,
                    "is_internal": is_internal,
                }
            else:
                rec = cyl_map[key]
                rec["area"] += farea
                rec["fb"] = [
                    min(rec["fb"][0], fb[0]), min(rec["fb"][1], fb[1]), min(rec["fb"][2], fb[2]),
                    max(rec["fb"][3], fb[3]), max(rec["fb"][4], fb[4]), max(rec["fb"][5], fb[5]),
                ]
        elif stype == GeomAbs_Plane:
            plane_faces += 1
            pl = surf.Plane()
            n = pl.Axis().Direction()
            nd = _canon_dir(n.X(), n.Y(), n.Z())
            nlbl = _axis_label(nd)
            loc = pl.Location()
            coord = 0.0
            is_ext = False
            if nlbl == "X":
                coord = round(loc.X(), 2)
                px_map[coord] = px_map.get(coord, 0.0) + farea
                is_ext = abs(coord - sbox[0]) < 0.05 or abs(coord - sbox[3]) < 0.05
            elif nlbl == "Y":
                coord = round(loc.Y(), 2)
                py_map[coord] = py_map.get(coord, 0.0) + farea
                is_ext = abs(coord - sbox[1]) < 0.05 or abs(coord - sbox[4]) < 0.05
            elif nlbl == "Z":
                coord = round(loc.Z(), 2)
                pz_map[coord] = pz_map.get(coord, 0.0) + farea
                is_ext = abs(coord - sbox[2]) < 0.05 or abs(coord - sbox[5]) < 0.05
            plane_list.append(PlaneFeature(
                feature_id="", part_number=part_number, normal_label=nlbl,
                normal=nd, coord=coord, area=round(farea, 1), is_extreme=is_ext,
                is_datum_candidate=False,
            ))
        else:
            other_faces += 1
        fexp.Next()

    # Build deduplicated CylinderFeature list
    cyl_features: List[CylinderFeature] = []
    max_dia = max((r["dia"] for r in cyl_map.values()), default=0.0)
    for idx, rec in enumerate(sorted(cyl_map.values(), key=lambda x: (-x["dia"], x["albl"], x["loc"])), 1):
        fb = tuple(round(v, 2) for v in rec["fb"])
        albl = rec["albl"]
        if albl == "X":
            alen = round(fb[3] - fb[0], 2)
        elif albl == "Y":
            alen = round(fb[4] - fb[1], 2)
        elif albl == "Z":
            alen = round(fb[5] - fb[2], 2)
        else:
            alen = round(max(fb[3] - fb[0], fb[4] - fb[1], fb[5] - fb[2]), 2)

        dia = round(rec["dia"], 2)
        is_int = rec["is_internal"]
        # Smart feature classification
        if not is_int:
            fclass = "OUTER_CYL"
            callout = f"Ø{dia:.2f} ±0.10 OD"
            s_ra = 3.2
        elif dia >= 18.0:
            fclass = "BORE"
            callout = f"Ø{dia:.2f} H7 THRU"
            s_ra = 1.6
        elif abs(dia - 8.0) < 0.15 or abs(dia - 6.0) < 0.15 or abs(dia - 10.0) < 0.15 or abs(dia - 12.0) < 0.15:
            fclass = "THREAD_OR_DOWEL"
            callout = f"Ø{dia:.2f} (M{int(round(dia))} CAND.)"
            s_ra = 3.2
        else:
            fclass = "HOLE"
            callout = f"Ø{dia:.2f} +0.20/-0.00"
            s_ra = 3.2

        cyl_features.append(CylinderFeature(
            feature_id=f"{part_number}-C{idx:02d}",
            part_number=part_number,
            diameter=dia,
            radius=round(rec["r"], 3),
            axis=rec["axis"],
            axis_label=albl,
            location=rec["loc"],
            span_bbox=fb,
            axial_length=alen,
            is_internal=is_int,
            feature_class=fclass,
            suggested_callout=callout,
            suggested_ra=s_ra,
            area=round(rec["area"], 1),
        ))

    # Merge plane features by (normal_label, coord) and flag datum candidates
    merged_planes: Dict[Tuple[str, float], PlaneFeature] = {}
    for pf in plane_list:
        k = (pf.normal_label, round(pf.coord, 1))
        if k not in merged_planes:
            merged_planes[k] = pf
        else:
            merged_planes[k].area = round(merged_planes[k].area + pf.area, 1)
            merged_planes[k].is_extreme = merged_planes[k].is_extreme or pf.is_extreme
    final_planes = sorted(merged_planes.values(), key=lambda p: (p.normal_label, -p.area))
    for i, pf in enumerate(final_planes, 1):
        pf.feature_id = f"{part_number}-P{i:02d}"
        if pf.is_extreme and pf.area > 0:
            pf.is_datum_candidate = True

    # Classify part as AXISYMMETRIC vs PRISMATIC
    # Axisymmetric: majority of area is cylindrical along one axis + minimal orthogonal flat faces
    dims = (round(sbox[3] - sbox[0], 2), round(sbox[4] - sbox[1], 2), round(sbox[5] - sbox[2], 2))
    cyl_area = sum(cf.area for cf in cyl_features)
    axis_counts = {"X": 0.0, "Y": 0.0, "Z": 0.0}
    for cf in cyl_features:
        if cf.axis_label in axis_counts:
            axis_counts[cf.axis_label] += cf.area
    dom_axis = max(axis_counts, key=axis_counts.get) if max(axis_counts.values()) > 0 else "Z"
    is_axisym = (
        cyl_area > 0.35 * max(area, 1.0)
        and len(cyl_features) >= 1
        and (
            (dom_axis == "Y" and len(px_map) == 0 and len(pz_map) == 0)
            or (dom_axis == "X" and len(py_map) == 0 and len(pz_map) == 0)
            or (dom_axis == "Z" and len(px_map) == 0 and len(py_map) == 0)
        )
    )

    return {
        "bbox": tuple(round(v, 3) for v in sbox),
        "dims": dims,
        "volume": round(vol, 2),
        "area": round(area, 2),
        "com": com,
        "num_faces": num_faces,
        "num_edges": num_edges,
        "cyl_faces": cyl_faces,
        "plane_faces": plane_faces,
        "other_faces": other_faces,
        "cylinders": cyl_features,
        "planes": final_planes,
        "planes_x": sorted(px_map.keys()),
        "planes_y": sorted(py_map.keys()),
        "planes_z": sorted(pz_map.keys()),
        "is_axisym": is_axisym,
        "dom_axis": dom_axis,
    }


def _detect_mating_fits(parts: List[PartInfo]) -> List[MatingFit]:
    """Find coaxial cylindrical features on different parts that likely mate or fit."""
    fits: List[MatingFit] = []
    seen = set()
    f_idx = 0
    for i in range(len(parts)):
        for j in range(i + 1, len(parts)):
            pa, pb = parts[i], parts[j]
            for ca in pa.cylinders:
                if ca.axis_label == "OBLIQUE":
                    continue
                for cb in pb.cylinders:
                    if cb.axis_label != ca.axis_label:
                        continue
                    # Compare center coordinates perpendicular to axis
                    al = ca.axis_label
                    if al == "X":
                        dc = math.hypot(ca.location[1] - cb.location[1], ca.location[2] - cb.location[2])
                    elif al == "Y":
                        dc = math.hypot(ca.location[0] - cb.location[0], ca.location[2] - cb.location[2])
                    else:
                        dc = math.hypot(ca.location[0] - cb.location[0], ca.location[1] - cb.location[1])
                    if dc > 0.5:
                        continue
                    # Check axial overlap
                    ax_idx = {"X": 0, "Y": 1, "Z": 2}[al]
                    ov = min(ca.span_bbox[ax_idx + 3], cb.span_bbox[ax_idx + 3]) - max(ca.span_bbox[ax_idx], cb.span_bbox[ax_idx])
                    if ov < 1.0:
                        continue
                    diff = abs(ca.diameter - cb.diameter)
                    if diff > 1.2:
                        continue
                    sig = (pa.part_number, pb.part_number, round(ca.diameter, 1), round(cb.diameter, 1), al)
                    if sig in seen:
                        continue
                    seen.add(sig)
                    f_idx += 1
                    is_fast = pa.is_cots or pb.is_cots
                    if is_fast and diff >= 0.2:
                        ftype, iso, rat = "FASTENER_CLEARANCE", "H13 (FREE FIT)", f"Standard fastener clearance ({diff:.2f} mm diametral)"
                    elif diff < 0.01:
                        ftype, iso, rat = "LINE_ON_LINE", "H7/h6 or M-THD", "Matched nominal diameter (thread/locating/press interface)"
                    elif diff <= 0.15:
                        ftype, iso, rat = "SLIP_CLEARANCE", "H7/g6", f"Precision sliding/slip fit ({diff:.2f} mm nominal clearance)"
                    else:
                        ftype, iso, rat = "CLEARANCE", "H11/c11", f"General assembly clearance ({diff:.2f} mm nominal)"
                    fits.append(MatingFit(
                        fit_id=f"FIT-{f_idx:02d}",
                        part_a=pa.part_number,
                        part_b=pb.part_number,
                        axis_label=al,
                        axis_center=ca.location,
                        dia_a=ca.diameter,
                        dia_b=cb.diameter,
                        nominal_clearance=round(diff, 3),
                        fit_type=ftype,
                        recommended_iso_fit=iso,
                        rationale=rat,
                    ))
    return fits


def analyze_step_assembly(step_path: str, standard: str = "ASME") -> AssemblyAnalysis:
    """Load and perform full Macro / Meso / Micro B-Rep analysis of any STEP assembly."""
    if not os.path.isfile(step_path):
        raise FileNotFoundError(f"STEP file not found: {step_path}")

    reader = STEPControl_Reader()
    status = reader.ReadFile(step_path)
    if str(status) != "IFSelect_ReturnStatus.IFSelect_RetDone":
        raise RuntimeError(f"OpenCASCADE failed to read STEP file: {step_path}")
    reader.TransferRoots()
    compound = reader.OneShape()

    solids = []
    exp = TopExp_Explorer(compound, TopAbs_SOLID)
    while exp.More():
        solids.append(TopoDS.Solid(exp.Current()))
        exp.Next()

    if not solids:
        raise RuntimeError(f"No 3D solids found in STEP file: {step_path}")

    raw_products = _parse_step_products(step_path)
    stem = os.path.splitext(os.path.basename(step_path))[0]
    raw_asm_name = raw_products[0] if raw_products else stem
    asm_id, asm_title = _split_part_name(raw_asm_name, 0)
    if not asm_id.startswith("ASM") and re.match(r"^(ASM-\d+)", stem, re.I):
        asm_id = re.match(r"^(ASM-\d+)", stem, re.I).group(1).upper()
        asm_title = stem[len(asm_id):].lstrip("_- ").replace("_", " ").upper()

    # Map solids to product names, always skipping an assembly-level PRODUCT header
    candidate_names = list(raw_products)
    if candidate_names and (
        re.search(r"assembly|coupling|subassy", candidate_names[0], re.I)
        or candidate_names[0].upper().startswith(asm_id)
    ):
        candidate_names = candidate_names[1:]

    solid_names = []
    for i in range(len(solids)):
        if i < len(candidate_names):
            solid_names.append(candidate_names[i])
        else:
            solid_names.append(f"PART-{i+1:02d}_Component_{i+1}")

    # Extract per-solid geometry and group identical parts (same part_number + rounded volume)
    grouped: Dict[tuple, dict] = {}
    order_keys = []
    decisions: List[DecisionRecord] = []
    d_seq = 0

    def log_dec(level, scope, cat, dec, ev, basis, prov):
        nonlocal d_seq
        d_seq += 1
        decisions.append(DecisionRecord(f"DEC-{d_seq:03d}", level, scope, cat, dec, ev, basis, prov))

    for s_idx, (solid, raw_nm) in enumerate(zip(solids, solid_names)):
        pn, desc = _split_part_name(raw_nm, s_idx + 1)
        geom = _extract_solid_features(solid, pn)
        gk = (pn, round(geom["volume"], 0))
        if gk not in grouped:
            grouped[gk] = {
                "pn": pn, "desc": desc, "raw": raw_nm, "indices": [s_idx], "geom": geom
            }
            order_keys.append(gk)
        else:
            grouped[gk]["indices"].append(s_idx)

    obbox = _bbox(compound)
    odims = (round(obbox[3] - obbox[0], 2), round(obbox[4] - obbox[1], 2), round(obbox[5] - obbox[2], 2))
    asm_scale = _choose_standard_scale(max(odims[0], odims[1]), max(odims[2], odims[1]), 118.0, 96.0)

    log_dec("MACRO", asm_id, "INPUT_CAD",
            f"Loaded {len(solids)} solids grouped into {len(order_keys)} unique BOM items.",
            f"STEP={os.path.basename(step_path)}, BBox={odims[0]}×{odims[1]}×{odims[2]} mm",
            "ISO-10303-21 STEP B-Rep", "EXTRACTED_BREP")
    log_dec("MACRO", asm_id, "PROJECTION_STANDARD",
            f"Applied {'Third-Angle Projection (ASME Y14.5-2018 / Y14.3)' if standard == 'ASME' else 'First-Angle Projection (ISO / BIS SP-46)'}.",
            "User/skill default aerospace drawing convention",
            "ASME Y14.5-2018 / NASA GSFC X-673-64-1F", "DERIVED_RULE")
    log_dec("MACRO", asm_id, "SHEET_FORMAT",
            "A3 Landscape (420 × 297 mm) with 10 mm frame, 8×6 zoning (right-to-left, bottom-to-top), Rev & Title blocks.",
            f"Assembly envelope {odims[0]}×{odims[1]}×{odims[2]} mm fits cleanly at SCALE {asm_scale}",
            "NASA GSFC X-673-64-1F Sec 1.3 & ISO A3", "DERIVED_RULE")

    parts: List[PartInfo] = []
    sheet_cursor = 2
    total_vol = 0.0
    total_mass = 0.0

    for item_no, gk in enumerate(order_keys, 1):
        g = grouped[gk]
        geom = g["geom"]
        pn, desc = g["pn"], g["desc"]
        qty = len(g["indices"])
        is_cots = bool(COTS_PATTERNS.search(g["raw"]) or COTS_PATTERNS.search(desc))
        mat_spec, dens, fin_spec, def_ra = _infer_material(f"{pn} {desc} {g['raw']}")
        mass_kg = (geom["volume"] / 1000.0) * dens / 1000.0  # mm^3 -> cm^3 -> g -> kg
        total_vol += geom["volume"] * qty
        total_mass += mass_kg * qty

        if is_cots:
            pclass = "HARDWARE"
            sheet_no = None
            pscale = "—"
            vstrat = "BOM_ONLY (COTS)"
            log_dec("MESO", pn, "COTS_CLASSIFICATION",
                    f"Excluded {pn} (Qty {qty}) from custom machining detail sheets; listed in Assembly BOM only.",
                    f"Name '{g['raw']}' matches standard fastener/hardware pattern",
                    "NASA GSFC X-673-64-1F / Machine Drawing Ch. 20", "DERIVED_RULE")
        else:
            pclass = "AXISYMMETRIC" if geom["is_axisym"] else "PRISMATIC"
            sheet_no = sheet_cursor
            sheet_cursor += 1
            if pclass == "AXISYMMETRIC":
                d_max = max(geom["dims"])
                pscale = _choose_standard_scale(d_max, d_max, 92.0, 92.0)
                vstrat = "END_VIEW + FULL_AXIAL_SECTION + ISO"
            else:
                pscale = _choose_standard_scale(geom["dims"][0], max(geom["dims"][1], geom["dims"][2]), 118.0, 78.0)
                vstrat = "FRONT + TOP + SECTION_A-A + ISO"

            log_dec("MESO", pn, "VIEW_STRATEGY",
                    f"Assigned Sheet {sheet_no} as {pclass} using {vstrat} at SCALE {pscale}.",
                    f"BBox={geom['dims'][0]}×{geom['dims'][1]}×{geom['dims'][2]} mm, cyl_faces={geom['cyl_faces']}, plane_faces={geom['plane_faces']}, dom_axis={geom['dom_axis']}",
                    "Machine Drawing Sec 3.7 & Ch. 4", "DERIVED_RULE")
            log_dec("MESO", pn, "MATERIAL_SPEC",
                    f"Proposed nominal material '{mat_spec}' (ρ={dens} g/cm³, est. {mass_kg*1000:.1f} g) & finish '{fin_spec}'.",
                    "STEP B-Rep contains geometry & part name only (no material density attribute)",
                    "AS9100D Aerospace Nominal Heuristic", "PROPOSED_ASSUMED")

        # Assign Datums & GD&T controls for custom parts
        datums = []
        gdt_list = []
        if not is_cots:
            # Primary Datum A: largest extreme planar face or bottom Z/axial datum
            if pclass == "AXISYMMETRIC":
                datums = [
                    {"datum": "A", "feature": "Primary flat shoulder / end face", "precedence": "Primary", "basis": "Controls axial seating & perpendicularity"},
                    {"datum": "B", "feature": f"Main bore / {geom['dom_axis']}-axis", "precedence": "Secondary", "basis": "Controls coaxiality & concentricity"},
                ]
                gdt_list = [
                    {"control": "CONCENTRICITY", "sym": "conc", "tol": "Ø0.02", "drf": "B", "target": "OD relative to Bore Axis", "basis": "ASME Y14.5-2018"},
                    {"control": "PERPENDICULARITY", "sym": "perp", "tol": "0.02", "drf": "B", "target": "End Face", "basis": "ASME Y14.5-2018"},
                    {"control": "CYLINDRICITY", "sym": "cyl", "tol": "0.01", "drf": "—", "target": "Primary Bore", "basis": "ASME Y14.5-2018"},
                ]
            else:
                datums = [
                    {"datum": "A", "feature": "Primary bottom / mating plane (Z min)", "precedence": "Primary", "basis": "Primary mounting/mating plane; 3-point contact"},
                    {"datum": "B", "feature": "Left/side extreme datum plane (X min)", "precedence": "Secondary", "basis": "2-point alignment edge"},
                    {"datum": "C", "feature": "Front/rear datum plane (Y extreme)", "precedence": "Tertiary", "basis": "1-point rotational constraint"},
                ]
                gdt_list = [
                    {"control": "FLATNESS", "sym": "flat", "tol": "0.03", "drf": "—", "target": "Datum A mating face", "basis": "ASME Y14.5-2018"},
                ]
                if any(cf.is_internal for cf in geom["cylinders"]):
                    gdt_list.append(
                        {"control": "POSITION", "sym": "pos", "tol": "Ø0.15", "drf": "A|B|C", "target": "Hole/bore pattern", "basis": "ASME Y14.5-2018"}
                    )
                if any(cf.feature_class == "BORE" for cf in geom["cylinders"]):
                    gdt_list.append(
                        {"control": "CYLINDRICITY", "sym": "cyl", "tol": "0.02", "drf": "—", "target": "Primary bore surface", "basis": "ASME Y14.5-2018"}
                    )

            for drec in datums:
                log_dec("MICRO", pn, "DATUM_ASSIGNMENT",
                        f"Datum {drec['datum']} ({drec['precedence']}): {drec['feature']}.",
                        drec["basis"], "NASA GSFC App A(c) — no implied datums", "DERIVED_RULE")

        parts.append(PartInfo(
            item_no=item_no,
            solid_indices=g["indices"],
            part_number=pn,
            description=desc,
            raw_name=g["raw"],
            qty=qty,
            is_cots=is_cots,
            bbox=geom["bbox"],
            dims=geom["dims"],
            volume_mm3=geom["volume"],
            surface_area_mm2=geom["area"],
            com=geom["com"],
            num_faces=geom["num_faces"],
            num_edges=geom["num_edges"],
            cyl_faces=geom["cyl_faces"],
            plane_faces=geom["plane_faces"],
            other_faces=geom["other_faces"],
            part_class=pclass,
            primary_axis=geom["dom_axis"],
            material_spec=mat_spec,
            density_g_cm3=dens,
            est_mass_kg=round(mass_kg, 4),
            finish_spec=fin_spec,
            default_ra=def_ra,
            sheet_number=sheet_no,
            sheet_scale=pscale,
            view_strategy=vstrat,
            cylinders=geom["cylinders"],
            planes=geom["planes"],
            planes_x=geom["planes_x"],
            planes_y=geom["planes_y"],
            planes_z=geom["planes_z"],
            datums=datums,
            gdt_controls=gdt_list,
        ))

    mating_fits = _detect_mating_fits(parts)
    for mf in mating_fits:
        log_dec("MICRO", asm_id, "MATING_FIT",
                f"{mf.part_a} (Ø{mf.dia_a:.2f}) × {mf.part_b} (Ø{mf.dia_b:.2f}) along {mf.axis_label}: {mf.fit_type} → {mf.recommended_iso_fit}.",
                mf.rationale, "ISO 286 / Machine Drawing Ch. 15", "DERIVED_RULE")

    custom_count = sum(1 for p in parts if not p.is_cots)
    cots_count = sum(1 for p in parts if p.is_cots)

    return AssemblyAnalysis(
        step_path=step_path,
        assembly_id=asm_id,
        assembly_title=asm_title or asm_id,
        raw_assembly_name=raw_asm_name,
        total_solids=len(solids),
        unique_parts=len(parts),
        custom_parts_count=custom_count,
        cots_parts_count=cots_count,
        total_sheets=1 + custom_count,
        overall_bbox=tuple(round(v, 3) for v in obbox),
        overall_dims=odims,
        total_volume_mm3=round(total_vol, 2),
        total_est_mass_kg=round(total_mass, 4),
        assembly_scale=asm_scale,
        parts=parts,
        solids=solids,
        compound_shape=compound,
        mating_fits=mating_fits,
        decisions=decisions,
        standard=standard,
    )
