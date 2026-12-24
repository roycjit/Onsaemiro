# 11: Laptop setup

**What to build:** The laptop is set up to run the prototype for two weeks without attention, and the steps are written down so they can be redone.

**Blocked by:** 01 (Skeleton: the laptop answers the phone)

**Status:** ready-for-human

> Since 10 December 2026 the Base is the Mac. Do this ticket with the [Mac runbook](../runbook-mac.md). The Windows items below apply only to the fallback laptop.

**Spec:** [prototype build spec](../spec.md)

- [ ] The service starts at login.
- [ ] A Windows Firewall rule allows the service on private networks only.
- [ ] Ollama uses the graphics chip (OLLAMA_IGPU_ENABLE=1) and keeps the model loaded (OLLAMA_KEEP_ALIVE=-1); `ollama ps` shows GPU.
- [ ] The laptop doesn't sleep while plugged in, and closing the lid does nothing.
- [ ] The token is set in the config and copied into the Shortcuts.
- [ ] The Library folder lives where I chose, and I've checked my employer's rules on personal data for this laptop.
- [ ] A short runbook records all of these steps.
