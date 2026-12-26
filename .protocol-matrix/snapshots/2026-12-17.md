# ACP Protocol Adaptation Matrix — 2026-12-17

_Generated at 2026-12-17T11:43:07+00:00_

- Agents in report: **43**
- Probed this run: **43**
- Reused unchanged versions: **0**
- `initialize` success: **42**
- `session/new` returned `auth_required`: **27**

Legend: `Capabilities` lists the capabilities advertised in the `initialize` response via `agentCapabilities` and `sessionCapabilities`.

```text
Agent               Version     Dist    Init      Auth                      Capabilities                                           
------------------  ----------  ------  --------  ------------------------  -------------------------------------------------------
amp-acp             0.13.0      binary  ok        terminal                  loadSession, session/list, session/resume              
antigravity-acp     1.5.32      binary  ok        agent                     loadSession, session/list, session/fork, session/resume
auggie              1.3.0       npx     ok        terminal                  loadSession, session/list, session/resume              
autohand            0.9.15      binary  ok        terminal                  loadSession, session/list, session/fork, session/resume
bob                 2.1.0       npx     ok        agent                     loadSession, session/list, session/resume              
claude-acp          0.118.1     npx     ok        terminal                  loadSession, session/list, session/fork, session/resume
cline               3.0.77      npx     ok        agent                     loadSession                                            
codebuddy-code      2.191.3     npx     ok        agent                     loadSession                                            
codex-acp           2.16.1      npx     ok        agent                     loadSession, session/list, session/fork, session/resume
cortex-code         1.0.73      binary  proc_err  -                         -                                                      
corust-agent        0.6.0       binary  ok        agent                     -                                                      
crow-cli            0.1.52      binary  ok        terminal                  loadSession, session/list, session/fork                
cursor              2026.12.15  binary  ok        agent                     loadSession, session/list                              
devin               3000.17.20  binary  ok        agent, terminal           loadSession, session/list                              
dimcode             0.5.38      npx     ok        terminal                  loadSession, session/list, session/fork, session/resume
dirac               0.6.7       npx     ok        agent, env_var, terminal  loadSession, session/list, session/fork, session/resume
factory-droid       1.36.0      npx     ok        agent                     loadSession, session/list, session/fork, session/resume
gemini              0.74.0      npx     ok        agent                     loadSession                                            
github-copilot      1.581.0     npx     ok        agent                     loadSession, session/list                              
github-copilot-cli  1.0.128     npx     ok        terminal                  loadSession, session/list                              
gitlab-duo          10.10.0     binary  ok        agent                     loadSession, session/list, session/resume              
glm-acp-agent       1.21.0      npx     ok        agent, env_var            loadSession, session/list, session/fork, session/resume
goose               1.63.0      binary  ok        agent                     loadSession, session/list                              
grok-build          1.0.115     npx     ok        agent                     loadSession, session/list, session/resume              
harn                0.10.204    binary  ok        agent                     loadSession, session/list, session/resume              
junie               4327.4.0    binary  ok        agent, terminal           loadSession, session/list, session/fork, session/resume
kilo                7.8.32      npx     ok        terminal                  loadSession, session/list, session/fork, session/resume
kimchi              1.66.0      binary  ok        agent                     loadSession, session/list, session/fork, session/resume
kimi                1.52.0      binary  ok        terminal                  loadSession, session/list, session/resume              
kimi-code           2.10.1      npx     ok        terminal                  loadSession, session/list, session/fork, session/resume
kiro                3.11.0      binary  ok        terminal                  -                                                      
minimax-code        0.8.8       npx     ok        env_var, terminal         loadSession, session/list, session/fork, session/resume
mistral-vibe        3.2.4       binary  ok        agent, terminal           loadSession, session/list, session/fork, session/resume
muse-code           1.5.0       binary  ok        agent                     loadSession, session/list, session/resume              
nova                1.1.71      npx     ok        terminal                  loadSession, session/list, session/fork, session/resume
opencode            2.6.0       binary  ok        terminal                  loadSession, session/list, session/fork, session/resume
opencode-v2         2.6.0       binary  ok        terminal                  loadSession, session/list, session/fork, session/resume
pi-acp              0.0.36      npx     ok        terminal                  loadSession, session/list                              
poolside            1.0.16      binary  ok        terminal                  loadSession, session/list                              
qoder               1.1.114     npx     ok        terminal                  loadSession, session/list, session/fork, session/resume
qwen-code           0.30.5      npx     ok        agent                     loadSession, session/list, session/resume              
sigit               1.7.12      npx     ok        agent                     loadSession, session/list, session/fork, session/resume
stakpak             0.3.88      binary  ok        agent                     loadSession                                            
```

## Method Probe Summary

| Method | Supported | Auth Required | Method Not Found | Other |
| --- | ---: | ---: | ---: | ---: |
| `session/list` | 30 | 7 | 4 | 2 |
| `session/fork` | 13 | 8 | 16 | 6 |
| `session/resume` | 16 | 13 | 10 | 4 |
| `session/stop` | 0 | 1 | 39 | 3 |
| `session/set_model` | 19 | 3 | 17 | 4 |
