# See what's in Interop-related objects
import inspect, math


# from utils.interop import _call0, dump_run_summary, dump_run_metrics


# Amanda testing #
#dump_run_metrics(m)
#dump_run_summary(rs)
#base = rs.nonindex_summary() if hasattr(rs, "nonindex_summary") else rs.total_summary()
#print("\n-- base quick view --")
#for k in ("reads", "reads_pf", "percent_gt_q30", "error_rate"):
#    v = _call0(base, k)
#    print(f"{k:18s} -> {v}")

### Functions ###
def call0(obj, name):
    v = getattr(obj, name, None)
    if v is None:
        return None
    try:
        return v() if callable(v) else v   # try to call
    except TypeError:
        return None                        # needed args → not a zero-arg accessor
    except Exception:
        return None


def dump_run_summary(rs):
    print("type(rs):", type(rs))
    # high-level facts
    lane_count = _call0(rs, "lane_count")
    print("lane_count:", lane_count)

    # total/nonindex summaries
    total = _call0(rs, "total_summary")
    non   = _call0(rs, "nonindex_summary") if hasattr(rs, "nonindex_summary") else None
    print("type(total_summary):", type(total))
    print("type(nonindex_summary):", type(non))

    def dump_metric_summary(ms, label):
        if ms is None:
            print(f"\n== {label}: <None> ==")
            return
        print(f"\n== {label} ==")
        # print all numeric zero-arg fields we can find
        nums = {}
        for name in dir(ms):
            if name.startswith("_"):
                continue
            val = _call0(ms, name)
            if isinstance(val, (int, float)) and not (isinstance(val, float) and math.isnan(val)):
                nums[name] = float(val)
        for k in sorted(nums):
            print(f"{k:28s} -> {nums[k]}")
        # print a few likely fields explicitly (if present)
        for k in ("reads", "reads_pf", "percent_gt_q30", "error_rate",
                  "percent_aligned", "projected_yield_g", "yield_g",
                  "first_cycle_intensity", "percent_occupied"):
            v = _call0(ms, k)
            if v is not None and not isinstance(v, (int, float)):  # just in case
                print(f"{k:28s} -> {v}")

    dump_metric_summary(total, "total_summary()")
    dump_metric_summary(non,   "nonindex_summary()")

    # lane-by-lane (each rs.at(i) is a metric_summary too)
    if isinstance(lane_count, int) and lane_count > 0:
        for i in range(lane_count):
            lane = rs.at(i)
            dump_metric_summary(lane, f"lane[{i}]")

def dump_run_metrics(m):
    print("type(m):", type(m))
    # list a handful of obvious zero-arg attributes if available
    for name in ("size", "read_count", "lane_count", "surface_count", "channel_count"):
        v = _call0(m, name)
        if v is not None:
            print(f"{name:20s} -> {v}")

    # show a few names on the object to explore
    names = [n for n in dir(m) if not n.startswith("_")]
    print("\nattrs (sample):", ", ".join(sorted(names)[:30]), "...")
