"""Chart annotations that explain why a trade was taken (drawn by the dashboard's trade chart).

Times are unix seconds. A box/line with t2=None extends to the trade's exit.
Each shape has a `step` that links it to an item in the trade's checklist.
"""

import pandas as pd


def ts(times: pd.DatetimeIndex, i: int) -> int:
    return int(times[i].timestamp())


def fmt_t(times: pd.DatetimeIndex, i: int) -> str:
    return times[i].strftime("%Y-%m-%d %H:%M")


def box(t1, t2, top, bottom, role, label, step, note=""):
    return dict(type="box", t1=t1, t2=t2, top=float(top), bottom=float(bottom), role=role, label=label, step=step, note=note)


def line(t1, t2, price, role, label, step, note="", dashed=False):
    return dict(type="line", t1=t1, t2=t2, price=float(price), role=role, label=label, step=step, note=note, dashed=dashed)


def point(t, price, role, label, step, note=""):
    return dict(type="point", t=t, price=float(price), role=role, label=label, step=step, note=note)


class Explainer:
    def __init__(self):
        self.shapes: list[dict] = []
        self.checklist: list[dict] = []

    def step(self, title: str, detail: str) -> int:
        self.checklist.append({"step": len(self.checklist) + 1, "title": title, "detail": detail})
        return len(self.checklist)

    def add(self, *shapes):
        self.shapes.extend(shapes)

    def done(self) -> dict:
        return {"shapes": self.shapes, "checklist": self.checklist}


def bos(ex: Explainer, times, last_bos, closes, tf: str, pivot: int) -> None:
    d, i, level, sidx = last_bos
    word = "high" if d == 1 else "low"
    s = ex.step(f"{tf} เทรนด์{'ขาขึ้น' if d == 1 else 'ขาลง'} — BOS ล่าสุด {'↑' if d == 1 else '↓'}",
                f"แท่ง {fmt_t(times, i)} ปิดที่ {closes[i]:.2f} {'เหนือ' if d == 1 else 'ใต้'} swing {word} {level:.2f} "
                f"({fmt_t(times, sidx)}) — นับเพราะเป็นราคาปิด ไม่ใช่แค่ไส้. Swing = pivot {pivot} แท่งซ้าย-ขวาบน {tf}.")
    ex.add(point(ts(times, sidx), level, "swing", f"Swing {word}", s, f"pivot {pivot} แท่ง, {word} {level:.2f}"),
           line(ts(times, sidx), ts(times, i), level, "bos", f"BOS {'↑' if d == 1 else '↓'}", s,
                f"ปิด {closes[i]:.2f} เบรก {level:.2f}"))


def premium_discount(ex: Explainer, times, sh, sl, d: int, mid: float, what: str, tf: str, points: bool = True) -> None:
    eq = (sh.price + sl.price) / 2
    pos = (mid - sl.price) / (sh.price - sl.price)
    side = "discount (ฝั่งซื้อ)" if mid < eq else "premium (ฝั่งขาย)"
    s = ex.step(f"{what} อยู่ใน {'discount' if d == 1 else 'premium'}",
                f"Range {tf} จาก low {sl.price:.2f} ({fmt_t(times, sl.idx)}) ถึง high {sh.price:.2f} ({fmt_t(times, sh.idx)}) "
                f"→ 50% = {eq:.2f}. กึ่งกลาง {what} {mid:.2f} อยู่ที่ {pos:.0%} ของ range (นับจาก low) "
                f"→ {'ต่ำกว่า' if mid < eq else 'สูงกว่า'} 50% = {side}. "
                f"กฎ: long ต้องอยู่ใต้ 50%, short ต้องอยู่เหนือ 50%.")
    t1 = ts(times, min(sh.idx, sl.idx))
    ex.add(box(t1, None, sh.price, eq, "premium", "Premium", s, f"{eq:.2f} – {sh.price:.2f}: short เท่านั้น"),
           box(t1, None, eq, sl.price, "discount", "Discount", s, f"{sl.price:.2f} – {eq:.2f}: long เท่านั้น"),
           line(t1, None, eq, "eq", "50% EQ", s, f"Equilibrium {eq:.2f}", dashed=True))
    if points:  # SMC structure already marks the true swing and leg extreme
        ex.add(point(ts(times, sh.idx), sh.price, "swing", "Range high", s, f"{sh.price:.2f}"),
               point(ts(times, sl.idx), sl.price, "swing", "Range low", s, f"{sl.price:.2f}"))


def fvg(ex: Explainer, times, i: int, top: float, bottom: float, d: int, min_size: float, tf: str, title: str) -> None:
    s = ex.step(title,
                f"แท่ง 1 ({fmt_t(times, i - 2)}) {'high' if d == 1 else 'low'} {(bottom if d == 1 else top):.2f}, "
                f"แท่ง 3 ({fmt_t(times, i)}) {'low' if d == 1 else 'high'} {(top if d == 1 else bottom):.2f} "
                f"→ ช่องว่าง {top - bottom:.2f} ที่แท่งกลางวิ่งผ่านเร็วจนไส้แท่ง 1 กับ 3 ไม่ซ้อนกัน. "
                f"ต้องกว้าง ≥ {min_size:.2f} (ขั้นต่ำ × ATR) → ผ่าน.")
    ex.add(box(ts(times, i - 2), None, top, bottom, "fvg", f"{'Bullish' if d == 1 else 'Bearish'} FVG ({tf})", s,
               f"{bottom:.2f} – {top:.2f}, กว้าง {top - bottom:.2f}"))


def ltf_confirmation(ex: Explainer, m5, info: dict, d: int, p) -> None:
    """5M sweep (optional) -> MSS -> FVG / close, from LtfSetup.info."""
    t = m5.times
    if "sweep" in info:
        i, level, sidx = info["sweep"]
        ext = m5.l[i] if d == 1 else m5.h[i]
        s = ex.step("5M กวาด liquidity",
                    f"แท่ง {fmt_t(t, i)} ไส้{'ลง' if d == 1 else 'ขึ้น'}ไปถึง {ext:.2f} เลย 5M swing {'low' if d == 1 else 'high'} "
                    f"{level:.2f} ({fmt_t(t, sidx)}) ไป {abs(ext - level):.2f} แล้วปิดกลับที่ {m5.c[i]:.2f}.")
        ex.add(line(ts(t, sidx), ts(t, i), level, "pool", "5M liquidity", s, f"Swing {level:.2f}"),
               point(ts(t, i), ext, "sweep", "Sweep", s, f"ไส้ {ext:.2f}, ปิด {m5.c[i]:.2f}"))
    if "mss" in info:
        _, i, level, sidx = info["mss"]
        s = ex.step(f"5M MSS {'↑' if d == 1 else '↓'}",
                    f"แท่ง {fmt_t(t, i)} ปิดที่ {m5.c[i]:.2f} {'เหนือ' if d == 1 else 'ใต้'} 5M swing "
                    f"{'high' if d == 1 else 'low'} {level:.2f} ({fmt_t(t, sidx)}) → โครงสร้างย่อยกลับตัว. pivot {p.ltf_pivot} แท่งบน 5M.")
        ex.add(line(ts(t, sidx), ts(t, i), level, "bos", f"MSS {'↑' if d == 1 else '↓'}", s, f"ปิด {m5.c[i]:.2f} เบรก {level:.2f}"),
               point(ts(t, sidx), level, "swing", "5M swing", s, f"{level:.2f}"))
    if "fvg" in info:
        i, top, bottom, min_size = info["fvg"]
        fvg(ex, t, i, top, bottom, d, min_size, "5M", "5M FVG หลัง MSS (จุดเข้า)")
    elif "close" in info:
        i = info["close"]
        s = ex.step("เข้าที่ราคาปิดแท่ง MSS", f"entry_mode=close: เข้าที่ {m5.c[i]:.2f} ({fmt_t(t, i)}).")
        ex.add(point(ts(t, i), m5.c[i], "entry", "Close entry", s))


def risk(ex: Explainer, d: int, entry: float, stop: float, rr: float, stop_note: str, target_note: str = "") -> None:
    ex.step("Entry, SL, TP",
            f"{'Long' if d == 1 else 'Short'} limit ที่ {entry:.2f}; SL {stop:.2f} ({stop_note}), risk {abs(entry - stop):.2f}; "
            f"TP ≥ {rr}R{(' ' + target_note) if target_note else ''}.")


def smc_structure(ex: Explainer, times, snap: dict, closes, tf: str) -> None:
    """Trend + range from SmcStructure.snapshot(): last BOS/CHoCH, true swing, leg extreme, IDM."""
    d, e, sw, leg = snap["bias"], snap["event"], snap["swing"], snap["leg"]
    up = d == 1
    arrow = "↑" if up else "↓"
    lo_hi, hi_lo = ("low", "high") if up else ("high", "low")
    if snap["confirmed"]:
        how = (f"ยืนยันแล้ว: ราคากวาด IDM {snap['idm'].price:.2f} ที่ {fmt_t(times, snap['idm_swept_at'])}"
               if snap["confirm_how"] == "IDM" else "ยืนยันแล้ว: ราคาย่อเกิน 50% ของ leg")
    else:
        how = "ยังไม่ยืนยัน (ต้องกวาด IDM หรือย่อเกิน 50% ก่อน BOS ครั้งถัดไปจึงจะนับ)"
    extreme = "ต่ำสุด" if up else "สูงสุด"
    origin = (f"= ราคา{extreme}ระหว่าง swing ที่ถูกเบรกกับแท่ง BOS (กฎข้อ 3)" if e["kind"] == "BOS"
              else "= ปลายสุดของ leg เดิมก่อน CHoCH (กฎข้อ 5)")
    s = ex.step(f"{tf} เทรนด์{'ขาขึ้น' if up else 'ขาลง'} — {e['kind']} ล่าสุด {arrow}",
                f"{e['kind']}: แท่ง {fmt_t(times, e['bar'])} ปิดที่ {closes[e['bar']]:.2f} "
                f"{'เหนือ' if up else 'ใต้'} {e['level']:.2f} (จากแท่ง {fmt_t(times, e['level_idx'])}) — นับเพราะเป็นราคาปิด ไม่ใช่แค่ไส้. "
                f"True swing {lo_hi} {sw.price:.2f} ({fmt_t(times, sw.idx)}) {origin}. "
                f"Leg {hi_lo} {leg.price:.2f} — {how}. "
                f"ถ้ามีแท่งปิด{'ต่ำกว่า' if up else 'เหนือ'} {sw.price:.2f} = CHoCH เทรนด์กลับ.")
    ex.add(line(ts(times, e["level_idx"]), ts(times, e["bar"]), e["level"], "bos", f"{e['kind']} {arrow}", s,
                f"ปิด {closes[e['bar']]:.2f} เบรก {e['level']:.2f}"),
           point(ts(times, sw.idx), sw.price, "swing", f"True swing {lo_hi}", s, f"{sw.price:.2f} — ปิดเลยจุดนี้ = CHoCH"),
           point(ts(times, leg.idx), leg.price, "swing", f"Leg {hi_lo}" + ("" if snap["confirmed"] else " (ยังไม่ยืนยัน)"), s,
                 f"{leg.price:.2f}"))
    if snap["idm"] is not None:
        idm = snap["idm"]
        end = ts(times, snap["idm_swept_at"]) if snap["idm_swept_at"] is not None else None
        ex.add(line(ts(times, idm.idx), end, idm.price, "eq", "IDM", s,
                    f"pullback แรกหลัง {e['kind']}: {idm.price:.2f}" + (" — ถูกกวาดแล้ว" if end else " — ยังไม่ถูกกวาด"),
                    dashed=True))
