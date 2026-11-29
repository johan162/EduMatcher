"""sim_scenarios (pm-sim-scenarios): labelled scenario sessions (Audit GUI AG27).

Scenario bots reproduce the behavioural patterns of the Audit GUI design
(§4.2) on purpose, and four benign look-alikes, each in a recorded
session with a label manifest, so that detectors can be measured against
ground truth (design §4.4, decision D7). They run only with an engine
configuration marked ``simulation: true``, and never connect to a
deployment: the engine runs in-process.
"""
