"""Solve each scheduling stage in the original priority and routing order."""
from collections import defaultdict
from ortools.sat.python import cp_model

def choose(options, ready, fixed):
    if not 1 <= len(options) <= 200:
        raise ValueError("Số phương án không hợp lệ.")
    model = cp_model.CpModel()
    machines = defaultdict(list)
    picks, costs = [], []
    for i, option in enumerate(options):
        use = model.new_bool_var(f"route_{i}")
        picks.append(use)
        ends = option["ends"]
        if not ends or len(ends) != len(ready):
            raise ValueError("Thiếu thông tin lô.")
        for row in option["planned"]:
            a, b, m, lot, preserved = row
            if not isinstance(a, int) or not isinstance(b, int) or b <= a:
                raise ValueError("Khung giờ không hợp lệ.")
            interval = model.new_optional_fixed_size_interval_var(a, b-a, use, f"{m}_{i}_{a}")
            machines[m].append(interval)
            if not preserved:
                model.add(a >= ready[lot-1]).only_enforce_if(use)
        # Exactly preserve the former end-time tie break by route order.
        costs.append((ends[-1]*len(options)+i)*use)
    for machine, a, b in fixed:
        if machine in machines:
            machines[machine].append(model.new_fixed_size_interval_var(a,b-a,"reserved"))
    for intervals in machines.values():
        model.add_no_overlap(intervals)
    model.add_exactly_one(picks)
    model.minimize(sum(costs))
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.max_time_in_seconds = 5
    if solver.solve(model) != cp_model.OPTIMAL:
        raise ValueError("CP-SAT chưa xác nhận được phương án hợp lệ. Chưa tạo lịch.")
    return next(i for i,p in enumerate(picks) if solver.value(p))
