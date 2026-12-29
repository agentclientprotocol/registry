# ACP Protocol Adaptation Matrix — 2026-12-09

_Generated at 2026-12-09T18:59:59+00:00_

- Agents in report: **43**
- Probed this run: **43**
- Reused unchanged versions: **0**
- `initialize` success: **40**
- `session/new` returned `auth_required`: **26**

Legend: `Capabilities` lists the capabilities advertised in the `initialize` response via `agentCapabilities` and `sessionCapabilities`.

```text
Agent               Version     Dist    Init      Auth                      Capabilities                                           
------------------  ----------  ------  --------  ------------------------  -------------------------------------------------------
amp-acp             0.13.0      binary  ok        terminal                  loadSession, session/list, session/resume              
antigravity-acp     1.5.2       binary  ok        agent                     loadSession, session/list, session/resume              
auggie              0.37.0      npx     ok        terminal                  loadSession, session/list                              
autohand            0.9.14      binary  ok        terminal                  loadSession, session/list, session/fork, session/resume
bob                 2.1.0       npx     ok        agent                     loadSession, session/list, session/resume              
claude-acp          0.116.0     npx     proc_err  -                         -                                                      
cline               3.0.76      npx     ok        agent                     loadSession                                            
codebuddy-code      2.190.0     npx     ok        agent                     loadSession                                            
codex-acp           2.13.0      npx     ok        agent                     loadSession, session/list, session/fork, session/resume
cortex-code         1.0.73      binary  proc_err  -                         -                                                      
corust-agent        0.6.0       binary  ok        agent                     -                                                      
crow-cli            0.1.52      binary  ok        terminal                  loadSession, session/list, session/fork                
cursor              2026.12.04  binary  ok        agent                     loadSession, session/list                              
devin               3000.16.16  binary  ok        agent, terminal           loadSession, session/list                              
dimcode             0.5.38      npx     ok        terminal                  loadSession, session/list, session/fork, session/resume
dirac               0.6.4       npx     ok        agent, env_var, terminal  loadSession, session/list, session/fork, session/resume
factory-droid       1.30.0      npx     ok        agent                     loadSession, session/list, session/fork, session/resume
gemini              0.73.0      npx     ok        agent                     loadSession                                            
github-copilot      1.579.0     npx     ok        agent                     loadSession, session/list                              
github-copilot-cli  1.0.123     npx     timeout   -                         -                                                      
gitlab-duo          10.8.0      binary  ok        agent                     loadSession, session/list, session/resume              
glm-acp-agent       1.19.0      npx     ok        agent, env_var            loadSession, session/list, session/fork, session/resume
goose               1.62.0      binary  ok        agent                     loadSession, session/list                              
grok-build          1.0.108     npx     ok        agent                     loadSession, session/list, session/resume              
harn                0.10.204    binary  ok        agent                     loadSession, session/list, session/resume              
junie               4231.4.0    binary  ok        agent, terminal           loadSession, session/list, session/fork, session/resume
kilo                7.8.32      npx     ok        terminal                  loadSession, session/list, session/fork, session/resume
kimchi              1.50.0      binary  ok        agent                     loadSession, session/list, session/fork, session/resume
kimi                1.52.0      binary  ok        terminal                  loadSession, session/list, session/resume              
kimi-code           2.9.1       npx     ok        terminal                  loadSession, session/list, session/fork, session/resume
kiro                3.10.0      binary  ok        terminal                  -                                                      
minimax-code        0.8.5       npx     ok        env_var, terminal         loadSession, session/list, session/fork, session/resume
mistral-vibe        3.2.1       binary  ok        agent, terminal           loadSession, session/list, session/fork                
muse-code           1.4.28      binary  ok        agent                     loadSession, session/list, session/resume              
nova                1.1.70      npx     ok        terminal                  loadSession, session/list, session/fork, session/resume
opencode            2.5.0       binary  ok        terminal                  loadSession, session/list, session/fork, session/resume
opencode-v2         2.5.0       binary  ok        terminal                  loadSession, session/list, session/fork, session/resume
pi-acp              0.0.35      npx     ok        terminal                  loadSession, session/list                              
poolside            1.0.16      binary  ok        terminal                  loadSession, session/list                              
qoder               1.1.108     npx     ok        terminal                  loadSession, session/list, session/fork, session/resume
qwen-code           0.29.7      npx     ok        agent                     loadSession, session/list, session/resume              
sigit               1.7.11      npx     ok        agent                     loadSession, session/list, session/fork, session/resume
stakpak             0.3.88      binary  ok        agent                     loadSession                                            
```

## Method Probe Summary

| Method | Supported | Auth Required | Method Not Found | Other |
| --- | ---: | ---: | ---: | ---: |
| `session/list` | 29 | 6 | 5 | 3 |
| `session/fork` | 13 | 7 | 16 | 7 |
| `session/resume` | 16 | 12 | 10 | 5 |
| `session/stop` | 0 | 1 | 37 | 5 |
| `session/set_model` | 18 | 4 | 15 | 6 |
