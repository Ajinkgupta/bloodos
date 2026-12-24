# Networking

The kernel drives a VirtIO network card and moves whole Ethernet frames. It understands none of them.
Everything else is in `services/netd`, an ordinary process and the only one holding `net.raw`:
DHCP, ARP, IPv4, ICMP echo, a DNS client and TCP. If it dies, init starts it again; open connections are lost.

## Who may reach what

Nothing by default. A process needs the `net` capability and an allowlist entry that matches exactly:

| Entry | Allows |
|---|---|
| `example.com:80` | TCP connections to that name and port |
| `listen:8080` | accepting connections on that port |
| `ping:10.0.2.2` | echo requests to that host |
| `*` | everything |

A list is at most 96 bytes, and a child's list can only contain entries of its parent's. The kernel
stores it, and the service asks the kernel for it on every new connection, so a program cannot claim
another identity. Names are not looked up unless the entry is allowed, because a lookup alone can leak
data. Revoking `net` closes the process's connections within a second.

A name is trusted to whoever controls its DNS: allowing `example.com:80` allows whatever address it
resolves to, including one on the local network.

For agents: `network = "example.com:80,listen:8080"` under `[permissions]` (docs/agents.md).

## Messages

Requests to service 1 are `operation, connection, argument, tag` (u64 each), then data. Replies are
`tag, status`, then data. `sdk/blood/net.blood` wraps them.

| Operation | Argument, data | Status |
|---|---|---|
| 1 connect | time limit in ms, "host:port" or "ping:host" | connection number |
| 2 send | data, up to 4000 bytes | bytes taken |
| 3 receive | time limit in ms | bytes, 0 at the end |
| 4 close | | 0 |
| 5 status | | 0, text |
| 6 listen | port | listener number |
| 7 accept | time limit in ms | connection number, caller's address |

Errors beyond the system call ones: -10 reset, -11 refused or no answer, -12 no such name, -13 network down.

## https (experimental)

`sdk/web` fetches pages over http and https for `net get` and `scrape`. TLS is Blood's own library,
which its authors call pre-alpha, unaudited and not for production. **Do not send passwords or keys through it.**
Certificates are always checked: name, dates and a path to a Mozilla root in `/system/etc/ca.pem`.
Only TLS 1.3 is spoken, so older servers are unreachable. Revocation is not checked. Without a hardware
random number generator, https is refused. Answers without a proper ending are errors.

`scrape text|links URL` and `scrape crawl URL PAGES DIR` turn pages into text. They obey robots.txt, wait at
least a second between pages when crawling, stay on one site, and call themselves `BloodOS`. Scripts
are not run, so a site that builds its pages in the browser yields little, and there is no login support.

## Limits

- IPv4 only. No IP fragments, UDP sockets or TCP extensions beyond segment size.
- TCP drops segments that arrive out of order and waits for them again, which is slow on lossy links.
- 24 connections, 8 per process. A process with `net` can flood the service's mailbox and slow others.
- Only the VirtIO card is supported, through its legacy interface.
