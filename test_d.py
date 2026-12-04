from tools import create_visit_log

result = create_visit_log(
    job_id="J1001",
    customer_id="C001",
    model="LG Dual Inverter",
    issue="CH05, no cooling",
    resolution="Checked wiring and reconnected PCB",
    parts_used=["GEN-RLY-16"],
)
print(result)