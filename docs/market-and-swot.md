# Market scan, competitors and SWOT

> Market scan and SWOT, checked 3 December 2026.

## Bottom line

No product in this scan does all four things the companion aims for: voice capture, filing into Spaces, local models on my own devices, and background work. Every part exists, but spread across different products.

- **Closest on privacy and background work:** open-source agents such as [OpenClaw](https://www.openclaw.ai) and [Hermes Agent](https://hermes-agent.nousresearch.com/) keep memory and skills on your own machine and run scheduled jobs. They need a technical setup and have no capture-first phone app.
- **Closest on capture:** [Mem](https://apps.apple.com/us/app/id1578757028) and [Voicenotes](https://voicenotes.com/pricing) turn voice notes into organized, searchable notes. Everything lives in their cloud.
- **Biggest platform move:** Apple's Siri AI reads personal context across apps, but [isn't available on iPhone or iPad in the EU](https://www.apple.com/newsroom/2026/06/due-to-dma-siri-ai-delayed-in-eu-for-ios-27-and-ipados-27/), with no timeline. The companion doesn't depend on Siri.

Two lessons for the prototype. OpenAI is [retiring ChatGPT Pulse](https://help-lb.openai.com/en/articles/12293630-chatgpt-pulse), its automatic morning brief, in favour of scheduled tasks users steer. And OpenClaw's skill marketplace [has carried hundreds of malicious skills](https://thehackernews.com/2026/02/researchers-find-341-malicious-clawhub.html), so safe defaults (H6) are a selling point.

## Market map

![Only tinkerer tools do a lot without a cloud; no phone-first app sits there](images/market-map.png)

Products are placed by zone, not by exact position; order inside a zone means nothing. Siri AI sits on the cloud side because it hands harder requests to Apple's servers.

## Competitor analysis

The closest rivals split the job in two. Agents run on your machine but don't capture; notes apps capture but keep everything in their cloud.

| Product | What it does | Where data lives | Price | What it lacks for this use |
| --- | --- | --- | --- | --- |
| [OpenClaw](https://www.openclaw.ai) | Personal agent reached through WhatsApp, Telegram and other chat apps; memory, skills, scheduled jobs | Your machine, as plain files | Free (MIT), plus model costs | Technical setup; no phone capture; no Spaces. Its skill marketplace has carried malware ([Unit 42](https://unit42.paloaltonetworks.com/openclaw-ai-supply-chain-risk/)) |
| [Hermes Agent](https://hermes-agent.nousresearch.com/) | Agent from Nous Research that writes its own skills; memory, scheduled automations, voice | Your machine | Free; hosted models from $20/month | Terminal first; no capture-first phone app |
| [Khoj](https://github.com/khoj-ai/khoj) | "AI second brain": search and chat over your documents, agents, automations | Your server, or their cloud | Free to self-host | Docker setup; built around existing documents, not voice capture |
| [Mem](https://apps.apple.com/us/app/id1578757028) | AI notes app; voice mode keeps audio and transcript and organizes notes for you | Their cloud, with offline editing | Free; Pro $12/month | No local models |
| [Voicenotes](https://voicenotes.com/pricing) | Voice-first notes: transcripts in 100+ languages, auto-tags, Ask AI, WhatsApp | Their cloud (encrypted, GDPR) | Free tier, paid plans | Tags instead of Spaces; no local models; no assistants |
| [ChatGPT](https://help-lb.openai.com/en/articles/12293630-chatgpt-pulse) | Cloud assistant with memory, projects and scheduled tasks; Pulse briefs are being retired | OpenAI's cloud | Free to Pro | Everything in the cloud; no Spaces you control |
| [Siri AI](https://www.apple.com/newsroom/2026/06/due-to-dma-siri-ai-delayed-in-eu-for-ios-27-and-ipados-27/) | Apple's new assistant: reads messages, mail and photos, acts in apps | On device and Apple's Private Cloud Compute | Included with the device | Not on iPhone or iPad in the EU; English only ([MacRumors](https://macrumors.com/guide/ios-27-siri)); no capture-and-file library |
| [PocketPal](https://github.com/a-ghorbani/pocketpal-ai) | Local-model chat on the phone, with voice | Your phone | Free; Plus is a one-time purchase | No memory, Spaces or sync |
| [Enclave](https://apps.apple.com/us/app/enclave-llama-ai-assistant/id6476614556), [Locally AI](https://apps.apple.com/us/app/6741426692), [Private LLM](https://apps.apple.com/app/id6448106860) | Local-model chat on iPhone | Your phone | Free to $4.99 | Same as PocketPal |
| [Anytype](https://doc.anytype.io/anytype-docs) | Local-first, encrypted notes workspace; syncs peer to peer on the local network | Your devices, optional encrypted backup | Free for personal use | Built for organizing by hand, not automatic filing |

Wearables that record everything are being absorbed by platforms. [Meta bought Limitless](https://www.techcrunch.com/2025/12/05/meta-acquires-ai-device-startup-limitless/) in December 2025 and stopped selling its pendant; [Amazon agreed to buy Bee](https://www.entrepreneur.com/business-news/andy-jassy/494971) in July 2025.

## SWOT

![The gap is real, but platforms and free agents are closing in](images/swot.png)

| | Helps | Hurts |
| --- | --- | --- |
| **Inside** | **Strengths:** nothing leaves my devices unless I allow; speak once, and it files itself; Spaces keep each topic's context separate; local models measured on each device | **Weaknesses:** one part-time builder, on a work laptop; slow local models (45 s to file a capture); Wi-Fi-only sync, so results wait until home; three platforms to build and maintain |
| **Outside** | **Opportunities:** no capture app keeps your data local; Siri AI isn't on EU iPhones, with no timeline; agent malware makes safe defaults sell; an open skill format (SKILL.md) to build on | **Threats:** big platforms all build personal memory; free agents (OpenClaw, Hermes) move fast; Siri AI may reach the EU and be enough; iPhone background limits and App Review |

The strongest opportunity is the empty spot itself: no capture app keeps your data on your own devices. The strongest threat is the platforms: Siri AI already reads personal context outside the EU, and Meta and Amazon have bought memory wearables.

## Sources

- [OpenClaw](https://www.openclaw.ai) and [OpenClaw overview](https://agentic-ai.readthedocs.io/en/latest/AgentPlatforms/openclaw/)
- [Unit 42: OpenClaw supply chain risk](https://unit42.paloaltonetworks.com/openclaw-ai-supply-chain-risk/) and [The Hacker News: 341 malicious ClawHub skills](https://thehackernews.com/2026/02/researchers-find-341-malicious-clawhub.html)
- [Hermes Agent](https://hermes-agent.nousresearch.com/) and [Hermes Agent docs](https://hermes-agent.nousresearch.com/docs)
- [Khoj on GitHub](https://github.com/khoj-ai/khoj)
- [Mem on the App Store](https://apps.apple.com/us/app/id1578757028)
- [Voicenotes pricing](https://voicenotes.com/pricing) and [Voicenotes on the App Store](https://apps.apple.com/app/6483293628)
- [OpenAI help: ChatGPT Pulse](https://help-lb.openai.com/en/articles/12293630-chatgpt-pulse)
- [Apple: Siri AI delayed in the EU](https://www.apple.com/newsroom/2026/06/due-to-dma-siri-ai-delayed-in-eu-for-ios-27-and-ipados-27/) and [MacRumors: Siri AI in iOS 27](https://macrumors.com/guide/ios-27-siri)
- [PocketPal AI](https://github.com/a-ghorbani/pocketpal-ai)
- [Enclave](https://apps.apple.com/us/app/enclave-llama-ai-assistant/id6476614556), [Locally AI](https://apps.apple.com/us/app/6741426692) and [Private LLM](https://apps.apple.com/app/id6448106860) on the App Store
- [Anytype docs](https://doc.anytype.io/anytype-docs)
- [TechCrunch: Meta acquires Limitless](https://www.techcrunch.com/2025/12/05/meta-acquires-ai-device-startup-limitless/) and [Entrepreneur: Amazon acquiring Bee](https://www.entrepreneur.com/business-news/andy-jassy/494971)
