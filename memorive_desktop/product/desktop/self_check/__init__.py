"""The program's self-check: app.py --desktop-test-mode --desktop-test-pdf <a PDF>.

Starts the program on the sample data (fixtures/), goes through it in real windows and writes a receipt with the
result of each check to the evidence folder. run.py has the order of the steps, steps_*.py what each does, checks.py
what must hold at the end, *_probes.py how the windows are looked at. Some steps move the mouse and photograph the
screen: nobody should use the computer meanwhile. Not part of a normal start; nothing in the program imports it but
app.py in that mode.
"""
