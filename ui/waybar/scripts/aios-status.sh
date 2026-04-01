#!/usr/bin/env bash
# Waybar custom module: shows AIOS/Ollama status in the bar

SOCKET="${AIOS_DIR:-$HOME/.aios}/daemon.sock"

if [[ ! -S "$SOCKET" ]]; then
  echo '{"text":" AIOS off","tooltip":"Daemon not running","class":"offline"}'
  exit 0
fi

result=$(python3 -c "
import socket, json, sys
try:
    sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    sock.settimeout(3)
    sock.connect('$SOCKET')
    sock.sendall(b'{\"action\":\"status\"}')
    sock.shutdown(socket.SHUT_WR)
    data = b''
    while True:
        chunk = sock.recv(4096)
        if not chunk: break
        data += chunk
    sock.close()
    d = json.loads(data)
    ollama = d.get('ollama','unknown')
    model  = d.get('default_model','?')
    models = d.get('models',[])
    short_model = model.split(':')[0] if ':' in model else model
    if ollama == 'online':
        print(json.dumps({
            'text': f' {short_model}',
            'tooltip': f'AIOS online\nOllama: {ollama}\nModel: {model}\nLoaded: {len(models)} model(s)',
            'class': 'online'
        }))
    else:
        print(json.dumps({'text':' no LLM','tooltip':'Ollama offline','class':'offline'}))
except Exception as e:
    print(json.dumps({'text':' error','tooltip':str(e),'class':'offline'}))
" 2>/dev/null)

echo "${result:-'{\"text\":\" AIOS\",\"class\":\"offline\"}'}"
