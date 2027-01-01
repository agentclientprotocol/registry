# ACP Protocol Adaptation Matrix — 2027-01-01

_Generated at 2027-01-01T13:42:49+00:00_

- Agents in report: **44**
- Probed this run: **44**
- Reused unchanged versions: **0**
- `initialize` success: **43**
- ACP v2 support: **3**
- `session/new` returned `auth_required`: **27**

`v2` is the answer to an `initialize` request for ACP v2: `ok` (v2), `v1` (the agent selected v1), `invalid` (the response doesn't match a version the client asked for), or an error.

Legend: `Capabilities` lists the capabilities advertised in the `initialize` response via `agentCapabilities` and `sessionCapabilities`.

```text
Agent               Version     Dist    Init      v2       Auth                      Capabilities                                           
------------------  ----------  ------  --------  -------  ------------------------  -------------------------------------------------------
amp-acp             0.15.0      binary  ok        ok       terminal                  loadSession, session/list, session/resume              
antigravity-acp     1.6.2       binary  ok        v1       agent, terminal           loadSession, session/list, session/fork, session/resume
auggie              1.3.1       npx     ok        v1       terminal                  loadSession, session/list, session/resume              
autohand            0.9.16      binary  ok        v1       terminal                  loadSession, session/list, session/fork, session/resume
bob                 2.2.0       npx     ok        v1       agent                     loadSession, session/list, session/resume              
claude-acp          0.120.1     npx     ok        ok       terminal                  loadSession, session/list, session/fork, session/resume
cline               3.0.77      npx     ok        v1       agent                     loadSession                                            
codebuddy-code      2.192.0     npx     ok        v1       agent                     loadSession                                            
codex-acp           2.18.0      npx     ok        ok       agent                     loadSession, session/list, session/fork, session/resume
cortex-code         1.0.73      binary  proc_err  -        -                         -                                                      
corust-agent        0.6.0       binary  ok        v1       agent                     -                                                      
crow-cli            0.1.56      binary  ok        v1       terminal                  loadSession, session/list, session/fork                
cursor              2026.12.29  binary  ok        v1       agent                     loadSession, session/list                              
devin               3000.18.13  binary  ok        v1       agent, terminal           loadSession, session/list                              
dimcode             0.5.50      npx     ok        v1       terminal                  loadSession, session/list, session/fork, session/resume
dirac               0.6.9       npx     ok        v1       agent, env_var, terminal  loadSession, session/list, session/fork, session/resume
factory-droid       1.44.1      npx     ok        v1       agent                     loadSession, session/list, session/fork, session/resume
fast-agent          0.11.10     uvx     ok        invalid  agent                     loadSession, session/list, session/resume              
gemini              0.74.1      npx     ok        v1       agent                     loadSession                                            
github-copilot      1.583.0     npx     ok        v1       agent                     loadSession, session/list                              
github-copilot-cli  1.0.129     npx     ok        v1       terminal                  loadSession, session/list                              
gitlab-duo          10.11.0     binary  ok        v1       agent                     loadSession, session/list, session/resume              
glm-acp-agent       1.21.1      npx     ok        v1       agent, env_var            loadSession, session/list, session/fork, session/resume
goose               1.64.0      binary  ok        v1       agent                     loadSession, session/list                              
grok-build          1.0.124     npx     ok        v1       agent                     loadSession, session/list, session/resume              
harn                0.10.205    binary  ok        v1       agent                     loadSession, session/list, session/resume              
junie               4327.12.0   binary  ok        v1       agent, terminal           loadSession, session/list, session/fork, session/resume
kilo                7.8.32      npx     ok        v1       terminal                  loadSession, session/list, session/fork, session/resume
kimchi              1.72.0      binary  ok        v1       agent, terminal           loadSession, session/list, session/fork, session/resume
kimi                1.52.0      binary  ok        v1       terminal                  loadSession, session/list, session/resume              
kimi-code           2.12.0      npx     ok        v1       terminal                  loadSession, session/list, session/fork, session/resume
kiro                3.14.0      binary  ok        v1       terminal                  -                                                      
minimax-code        0.9.4       npx     ok        v1       env_var, terminal         loadSession, session/list, session/fork, session/resume
mistral-vibe        3.2.10      binary  ok        v1       agent, terminal           loadSession, session/list, session/fork, session/resume
muse-code           1.5.5       binary  ok        v1       agent                     loadSession, session/list, session/resume              
nova                1.1.72      npx     ok        invalid  terminal                  loadSession, session/list, session/fork, session/resume
opencode            2.7.0       binary  ok        v1       terminal                  loadSession, session/list, session/fork, session/resume
opencode-v2         2.7.0       binary  ok        v1       terminal                  loadSession, session/list, session/fork, session/resume
pi-acp              0.0.36      npx     ok        v1       terminal                  loadSession, session/list                              
poolside            1.0.16      binary  ok        v1       terminal                  loadSession, session/list                              
qoder               1.2.9       npx     ok        v1       terminal                  loadSession, session/list, session/fork, session/resume
qwen-code           0.36.0      npx     ok        v1       terminal                  loadSession, session/list, session/fork, session/resume
sigit               1.7.13      npx     ok        v1       agent                     loadSession, session/list, session/fork, session/resume
stakpak             0.3.88      binary  ok        v1       agent                     loadSession                                            
```

## Method Probe Summary

| Method | Supported | Auth Required | Method Not Found | Other |
| --- | ---: | ---: | ---: | ---: |
| `session/list` | 31 | 7 | 4 | 2 |
| `session/fork` | 15 | 8 | 16 | 5 |
| `session/resume` | 17 | 13 | 10 | 4 |
| `session/stop` | 0 | 1 | 40 | 3 |
| `session/set_model` | 19 | 3 | 17 | 5 |
