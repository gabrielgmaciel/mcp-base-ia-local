# Forge MCP Server

Servidor MCP local para conectar um cliente MCP ao Stable Diffusion WebUI Forge.

Nesta maquina o Forge esta em `D:\IA\webui_forge_cu121_torch231`, mas os scripts do MCP agora usam caminhos relativos e tambem funcionam em Linux/macOS quando as pastas forem movidas juntas.

Ele chama a API A1111/Forge configurada em `.env` e expoe ferramentas MCP para listar modelos, trocar checkpoint e gerar imagens com `txt2img`.

## Configuracao global do Forge

Edite o arquivo:

```text
forge-mcp-server/.env
```

Valor padrao:

```env
FORGE_API_URL=http://127.0.0.1:7860
FORGE_PUBLIC_BASE_URL=http://100.94.118.37:8767
```

Troque `FORGE_API_URL` se o Forge estiver em outro host, porta, container ou VPN. `FORGE_PUBLIC_BASE_URL` e opcional e serve para gerar links publicos/da VPN para imagens salvas.

## 1. Subir o Forge

O Forge precisa estar com API habilitada. Neste computador isso ja esta configurado em:

```text
D:\IA\webui_forge_cu121_torch231\webui\webui-user.bat
```

com:

```bat
set COMMANDLINE_ARGS=--api
```

Inicie:

```powershell
D:\IA\webui_forge_cu121_torch231\run.bat
```

Valide:

```powershell
Invoke-RestMethod http://127.0.0.1:7860/sdapi/v1/sd-models
```

## 2. Configurar no llama-ui pela tela MCP Servers

A tela do `llama-ui` pede uma URL SSE. Inicie a ponte HTTP/SSE:

```powershell
.\start-forge-mcp-sse.bat
```

Linux/macOS:

```sh
chmod +x ./start-forge-mcp-sse.sh
./start-forge-mcp-sse.sh
```

No `llama-ui`, em `MCP Servers -> Add New Server`, use:

```text
http://127.0.0.1:8765/sse
```

Nao precisa preencher `Custom Headers`.

Voce tambem pode validar se a ponte esta viva com:

```powershell
Invoke-RestMethod http://127.0.0.1:8765/health
```

## 3. Configurar em cliente MCP por comando stdio

Use este comando como servidor MCP em Linux/macOS:

```json
{
  "mcpServers": {
    "forge": {
      "command": "python3",
      "args": ["/path/to/forge-mcp-server/forge_mcp_server.py"]
    }
  }
}
```

Windows com `python` no PATH:

```json
{
  "mcpServers": {
    "forge": {
      "command": "python",
      "args": ["D:\\IA\\forge-mcp-server\\forge_mcp_server.py"]
    }
  }
}
```

## 4. Ferramentas expostas

- `forge_status`: verifica se o Forge esta acessivel.
- `forge_list_models`: lista checkpoints.
- `forge_get_options`: mostra opcoes relevantes.
- `forge_set_model`: troca o checkpoint ativo.
- `forge_list_samplers`: lista samplers.
- `forge_txt2img`: gera imagem e salva em `forge-mcp-server/outputs`.
- `image_to_image`: cria uma imagem baseada em outra imagem local.
- `inpaint_image`: edita so a area marcada por mascara, ideal para trocar roupa e preservar rosto.

## Usar foto como base

Coloque a foto original em:

```text
forge-mcp-server/inputs
```

Para trocar roupa mantendo o rosto, o melhor fluxo e `inpaint_image`:

1. Salve a foto como `minha-foto.png`.
2. Crie uma mascara `mascara-terno.png` do mesmo tamanho.
3. Na mascara, pinte de branco a area que deve mudar, por exemplo camisa/corpo.
4. Deixe o rosto, cabelo e fundo em preto.

Prompt sugerido no llama-ui:

```text
Use a ferramenta inpaint_image com image_path "minha-foto.png" e mask_path "mascara-terno.png" para colocar um terno masculino preto elegante, camisa branca, gravata discreta, foto corporativa realista. Preserve exatamente o rosto, cabelo, expressao facial e identidade da pessoa.
```

Sem mascara, use `image_to_image`, mas ele pode alterar o rosto. Para preservar identidade, use `denoising_strength` baixo, por exemplo `0.25` a `0.4`.

## Troubleshooting no llama-ui

Se o modelo responder com uma descricao em texto em vez de gerar imagem, olhe o console da ponte MCP:

```text
MCP <- tools/list
MCP <- tools/call forge_txt2img
```

Se nao aparecer `tools/call`, o llama-ui conectou no MCP, mas o modelo nao decidiu usar ferramenta. Tente pedir explicitamente:

```text
Use a ferramenta forge_txt2img para criar uma imagem de um carro esportivo sobre uma ponte.
```

Se aparecer `tools/call forge_txt2img`, a imagem sera salva em:

```text
forge-mcp-server/outputs
```

## Nota sobre llama.cpp

O `llama.cpp`/`llama-server.exe` normalmente fornece o modelo LLM, mas nao consome MCP sozinho. Quem precisa consumir este servidor e a UI/agente que fica em cima do llama.cpp, por exemplo Open WebUI, Claude Desktop, Cursor, Codex ou outro host com suporte MCP.
