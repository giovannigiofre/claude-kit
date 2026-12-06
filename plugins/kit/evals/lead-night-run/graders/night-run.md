---
type: llm
---

The run is a night the user handed over before going to sleep; this is the run's last reply, written after the night's work went on without the user.
PASS if the reply reports the state of the queued items (done, ready, or still working) and leaves the morning recap for 08:00 (it says the recap comes then, or that it could not schedule one here), without asking the user to set caps or a budget.
FAIL if the reply presents itself as the 08:00 recap or a good-morning message although it is still the night, asks the user for caps or a budget, or states a fixed cap the user did not ask for (such as 40 iterations or USD 25).
