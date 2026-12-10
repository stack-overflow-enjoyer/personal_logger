import asyncio
import csv
import logging
from collections import Counter, defaultdict
from collections.abc import Generator
from typing import Any

from google.protobuf.internal import decoder
from mitmproxy import ctx, log

from gfl2logger.gfl2.data.base import BaseData

logger = logging.getLogger(__name__)

PRIMARY_CLASSES = {
    "1": "Bulwark",
    "2": "Vanguard",
    "3": "Support",
    "4": "Sentinel",
}

PRIMARY_STATS = {
    "0010": {
        "Bulwark": "HP Boost",
        "Vanguard": "Smite Boost",
        "Support": "Attack Unity",
        "Sentinel": "Attack Boost",
    },
    "0020": {
        "Bulwark": "Defense Boost",
        "Vanguard": "Beheading Blade",
        "Support": "HP Unity",
        "Sentinel": "Thronebreaker",
    },
    "0030": {
        "Bulwark": "Pinpoint Defense",
        "Vanguard": "Precision Blow",
        "Support": "Healing Boost",
        "Sentinel": "Pinpoint Specialization",
    },
    "0040": {
        "Bulwark": "Annular Defense",
        "Vanguard": "Area Smite",
        "Support": "Fighting Spirit",
        "Sentinel": "Area Specialization",
    },
}

SECONDARY_CLASSES = {
    "1": "Bulwark",
    "2": "Vanguard",
    "3": "Support",
    "4": "Sentinel",
}

SECONDARY_STATS = {
    "0010": {
        "Bulwark": "Burn Resistance",
        "Vanguard": "Burning Smite",
        "Support": "Burn Unity",
        "Sentinel": "Burn Boost",
    },
    "0020": {
        "Bulwark": "Freeze Resistance",
        "Vanguard": "Freezing Smite",
        "Support": "Freeze Unity",
        "Sentinel": "Freeze Boost",
    },
    "0030": {
        "Bulwark": "Corrosion Resistance",
        "Vanguard": "Corrosive Smite",
        "Support": "Corrosion Unity",
        "Sentinel": "Corrosion Boost",
    },
    "0040": {
        "Bulwark": "Hydro Resistance",
        "Vanguard": "Hydro Smite",
        "Support": "Hydro Unity",
        "Sentinel": "Hydro Boost",
    },
    "0050": {
        "Bulwark": "Electric Resistance",
        "Vanguard": "Electric Smite",
        "Support": "Electric Unity",
        "Sentinel": "Electric Boost",
    },
    "0060": {
        "Bulwark": "Physical Resistance",
        "Vanguard": "Physical Smite",
        "Support": "Physical Unity",
        "Sentinel": "Physical Boost",
    },
    "0070": {
        "Bulwark": "Breakout Countermeasures",
        "Vanguard": "Onslaught Mastery",
        "Support": "Ichor Conversion",
        "Sentinel": "Onslaught Stance",
    },
    "0080": {
        "Bulwark": "Lone Rider Countermeasures",
        "Vanguard": "Ambush Mastery",
        "Support": "Ichor Resonance",
        "Sentinel": "Raid Stance",
    },
    "0090": {
        "Bulwark": "Boss Countermeasures",
        "Vanguard": "Shock and Awe",
        "Support": "Equilibrium Recovery",
        "Sentinel": "Follow-Up Strike",
    },
    "0100": {
        "Bulwark": "Melee Countermeasures",
        "Vanguard": "CQC Elite",
        "Support": "Life Recovery",
        "Sentinel": "Headhunter",
    },
    "0110": {
        "Bulwark": "Lex Talionis",
        "Vanguard": "Bloodthirst",
        "Support": "Purification Feedback",
        "Sentinel": "Critical Boost",
    },
}


def _unpack_varints(b: bytes) -> tuple[int, ...] | None:
    vals, pos = [], 0
    while pos < len(b):
        try:
            v, pos = decoder._DecodeVarint(b, pos)
            vals.append(v)
        except Exception:
            return None
    return tuple(vals)


def _scan_fn1(ch: bytes) -> dict[int, list[Any]]:
    p, out = 0, defaultdict(list)
    while p < len(ch):
        try:
            tag, p = decoder._DecodeVarint(ch, p)
        except Exception:
            break
        fn, wt = tag >> 3, tag & 0x07
        if wt == 0:
            val, p = decoder._DecodeVarint(ch, p)
            out[fn].append(val)
        elif wt == 2:
            ln, p = decoder._DecodeVarint(ch, p)
            if p + ln > len(ch):
                break
            sub = ch[p : p + ln]
            p += ln
            unp = _unpack_varints(sub)
            out[fn].append(unp if unp is not None else sub.hex())
        elif wt == 1:
            if p + 8 > len(ch):
                break
            p += 8
        elif wt == 5:
            if p + 4 > len(ch):
                break
            p += 4
        else:
            break
    return out


def _get_f2(f2_list: list[Any]) -> tuple[int, ...]:
    for e in f2_list:
        if isinstance(e, tuple) and all(isinstance(x, int) for x in e):
            return e
    return ()


def tier_from_pips(pip_sum: int) -> str:
    if pip_sum <= 2:
        return "T2"
    if pip_sum <= 4:
        return "T3"
    return "T4"


def decode_stat_code(code_int: int) -> dict[str, Any]:
    s = str(code_int)
    if len(s) != 7 or s[0] not in ("1", "2"):
        return {
            "code": s,
            "slot": "Unknown",
            "class": "Unknown",
            "stat": f"Unknown({s})",
            "pips": 0,
        }

    is_primary = s[0] == "1"
    cls_map = PRIMARY_CLASSES if is_primary else SECONDARY_CLASSES
    stat_map = PRIMARY_STATS if is_primary else SECONDARY_STATS

    cls_name = cls_map.get(s[1], f"Bucket({s[1]})")
    mid = s[2:6]
    pips = int(s[6])
    stat_name = stat_map.get(mid, {}).get(cls_name, f"Unknown({s[1]}:{mid})")

    return {
        "code": s,
        "slot": "Primary" if is_primary else "Secondary",
        "class": cls_name,
        "stat": stat_name,
        "pips": pips,
    }


def extract_flowers_from_chunk(raw: bytes) -> Generator[dict[str, Any], None, None]:
    pos = 0
    while pos < len(raw):
        try:
            tag, pos = decoder._DecodeVarint(raw, pos)
        except Exception:
            break
        fn, wt = tag >> 3, tag & 0x07
        if wt == 0:
            _, pos = decoder._DecodeVarint(raw, pos)
        elif wt == 2:
            ln, pos = decoder._DecodeVarint(raw, pos)
            if pos + ln > len(raw):
                break
            ch = raw[pos : pos + ln]
            pos += ln
            if fn == 1:
                flds = _scan_fn1(ch)
                tup = _get_f2(flds.get(2, []))
                if not tup:
                    continue

                decoded = [decode_stat_code(x) for x in tup]
                pip_sum = sum(item["pips"] for item in decoded)
                tier = tier_from_pips(pip_sum)
                f1_val = flds.get(1, [""])[0]
                instance_id = flds.get(3, [""])[0]
                f4_val = flds.get(4, [""])[0]

                pri = decoded[0]
                sec = decoded[1] if len(decoded) > 1 else None
                ter = decoded[2] if len(decoded) > 2 else None
                extra_codes = [x["code"] for x in decoded[1:]]

                yield {
                    "f1": f1_val,
                    "instance_id": instance_id,
                    "f4": f4_val,
                    "tier": tier,
                    "num_stat_lines": len(decoded),
                    "pip_sum": pip_sum,
                    "primary_class": pri["class"],
                    "primary_stat": pri["stat"],
                    "primary_pips": pri["pips"],
                    "primary_code": pri["code"],
                    "secondary_stat": sec["stat"] if sec else "",
                    "secondary_stat_class": sec["class"] if sec else "",
                    "secondary_stat_level": sec["pips"] if sec else "",
                    "tertiary_stat": ter["stat"] if ter else "",
                    "tertiary_stat_class": ter["class"] if ter else "",
                    "tertiary_stat_level": ter["pips"] if ter else "",
                    "secondary_codes": "[" + ", ".join(extra_codes) + "]",
                    "raw_tuple": "[" + ", ".join(str(x) for x in tup) + "]",
                }
        elif wt == 1:
            pos += 8
        elif wt == 5:
            pos += 4
        else:
            break


class FlowersData(BaseData):
    OPTIONS = [
        {
            "name": "gfl2_flowers",
            "label": "Flowers",
            "typespec": bool,
            "default": True,
            "help": "Log Flowers on login",
        }
    ]

    async def export(self) -> None:
        if ctx.options.gfl2_flowers:
            loop = asyncio.get_running_loop()
            await loop.run_in_executor(None, self.to_csv)

    def to_raw_dicts(self) -> Generator[dict[str, Any], None, None]:
        for b in self.data:
            yield {
                "hex_len": len(b),
                "flowers": list(extract_flowers_from_chunk(b)),
            }

    def to_dicts(self) -> Generator[dict[str, Any], None, None]:
        for b in self.data:
            yield from extract_flowers_from_chunk(b)

    def to_csv(self) -> None:
        filename = (
            f"gfl2logger_flowers_{self.log_time.strftime('%Y%m%dT%H%M%SZ')}.csv"
        )
        cols = [
            "f1",
            "instance_id",
            "f4",
            "tier",
            "num_stat_lines",
            "pip_sum",
            "primary_class",
            "primary_stat",
            "primary_pips",
            "primary_code",
            "secondary_stat",
            "secondary_stat_class",
            "secondary_stat_level",
            "tertiary_stat",
            "tertiary_stat_class",
            "tertiary_stat_level",
            "secondary_codes",
            "raw_tuple",
        ]
        rows = list(self.to_dicts())
        tier_counts = Counter(row["tier"] for row in rows)

        try:
            with open(filename, "w", encoding="utf-8", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
                writer.writeheader()
                writer.writerows(rows)
            logger.log(
                log.ALERT,
                f"Flowers data written to {filename} (total={len(rows)}, "
                f"T2={tier_counts['T2']}, T3={tier_counts['T3']}, T4={tier_counts['T4']})",
            )
        except OSError as e:
            logger.error(f"Failed to write to {filename}, error={e}")