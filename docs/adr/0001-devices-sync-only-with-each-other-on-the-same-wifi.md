---
status: accepted
---

# Devices sync only with each other, on the same Wi-Fi

Every device keeps a shared History of changes. Whenever two of my devices are on the same Wi-Fi, each gives the other what it is missing. There is no cloud copy, no relay and no link from outside the local network. Privacy ranks first among the principles, so we accept the delay: being away from every Base postpones processing but never loses anything.

## Considered options

- **Hub-and-spoke with one fixed home base.** Rejected because the main device has to be switchable, for example two months at the Windows PC instead of the laptop.
- **An encrypted link between my devices from anywhere.** Rejected because it adds a network path from outside. On iPhone it would also take the single VPN slot and clash with Tailscale or a work VPN.
- **An encrypted cloud relay that stores data it can't read (feature G5).** Not now. It stays an optional later idea.

## Consequences

- Satellites sync only with Bases, never with each other.
- When the same item is edited on two devices, the newer edit wins and the older one is kept in History and flagged. Every device applies this rule the same way.
- Two Bases in different places catch up only through the phone. The phone carries the small changes (text Memories, edits, "processed by" marks). Raw audio and photos stay on the Base that has them until the Bases meet.
- Away from every Base, a Doorbell (a Telegram bot message with no content) can say an assistant result is waiting. The result itself can only be read on a Base's Wi-Fi. A challenge is logged against H5 to revisit this when assistants are built.
- Removing a device makes the others refuse to sync with it. The removed device can only wipe itself if it meets a group device again.
