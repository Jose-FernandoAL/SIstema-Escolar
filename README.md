# EJRC · Gestão escolar

Aplicação web para secretaria, professores e alunos. O frontend React chama uma API FastAPI; a API guarda dados no PostgreSQL do Neon. A senha de banco e a chave JWT ficam somente no servidor.

## Executar localmente

1. Copie `.env.example` para `.env` e preencha `SECRET_KEY` com uma chave aleatória e os dados da primeira conta da secretaria. O backend lê `.env` e `.env.local`; o Neon CLI mantém a conexão e as variáveis Realtime em `.env.local`.
2. Instale o backend e o frontend:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\Activate.ps1
   pip install -r backend\requirements.txt
   npm install
   ```

3. Inicie a API, o serviço de consulta ao vivo e a página em três terminais, na raiz do projeto:

   ```powershell
   npm run server
   npm run realtime
   npm run dev
   ```

O item **Atualizações ao vivo** demonstra o Neon Realtime com a tabela pública `realtime_events`. A consulta `SELECT` é selada pelo serviço Node e o navegador assina o resultado usando `@neon/realtime`. O segredo fica no servidor; somente a URL pública do WebSocket é incluída no frontend. Para usar esse recurso, mantenha os valores do Neon em `.env.local` e deixe o serviço `npm run realtime` ativo.

Com `npm run realtime` ativo, `npm run realtime:smoke -- "mensagem exata"` aguarda uma nova linha com esse texto e confirma quando o assinante SDK a recebe.

## Publicação web

O frontend estático não encaminha `/api` nem `/realtime-live` automaticamente. Se a API e o serviço ao vivo estiverem em outros endereços, configure no ambiente de build do frontend:

- `VITE_API_URL`: endereço público da API FastAPI, por exemplo `https://api.escola.com`.
- `VITE_NEON_REALTIME_URL`: URL pública WebSocket do Neon Realtime.
- `VITE_NEON_SEALED_QUERY_URL`: URL pública do serviço Node em `/sealed`, por exemplo `https://realtime.escola.com/sealed`.

Depois, gere e publique um novo build com `npm run build`. No servidor, configure `CORS_ORIGINS` para o domínio do frontend e `NEON_REALTIME_CORS_ORIGINS` com esse mesmo domínio. Publique o serviço Node com `npm run realtime:prod`, configure `NEON_REALTIME_HOST=0.0.0.0` quando ele precisar receber conexões externas e disponibilize `/sealed` no endereço de `VITE_NEON_SEALED_QUERY_URL`. Em hospedagem no mesmo domínio, configure o proxy de `/api` e `/realtime-live`; nesse caso, `VITE_API_URL` pode ficar vazio e o serviço ao vivo pode usar o proxy.

Para publicar a interface e a API FastAPI na mesma origem Vercel, o entrypoint é `backend/server.py`; ele também serve o build React em `dist`. `pyproject.toml` define o entrypoint e executa `npm run build`. Configure `DATABASE_URL` e `SECRET_KEY` nas variáveis privadas do projeto Vercel e publique com `vercel --prod`.

`DATABASE_URL` e `NEON_REALTIME_SECRET` são variáveis privadas do servidor; nunca use o prefixo `VITE_` nelas.

Na primeira inicialização a API cria as tabelas e a conta de secretaria indicada em `INITIAL_ADMIN_*`, se ainda não existir um administrador.

## Perfis

- **Secretaria (`admin`)**: cria e edita turmas, alunos, professores, disciplinas, associações e notas. Pode desativar cadastros.
- **Professor (`teacher`)**: consulta alunos de suas turmas e lança, edita ou remove notas nas disciplinas atribuídas.
- **Aluno (`student`)**: visualiza somente as notas do próprio cadastro.

O acesso inicial do aluno é feito com o CPF e a senha temporária formada pelos quatro últimos dígitos do CPF. A secretaria pode cadastrar aluno individualmente (nome, CPF, matrícula e turma) ou importar alunos por PDF. O importador lê listas simples `Nome | Matrícula` e relatórios escolares “Alunos das Turmas”; nesses relatórios, o ano vem do início do código e a turma da letra final, então o destino é detectado automaticamente. Relatórios com vários grupos podem ser importados de uma vez; matrículas repetidas são unificadas e turmas ausentes são criadas. O CPF não é necessário no arquivo; após importar, a secretaria cadastra o CPF no perfil do aluno para liberar o login.

## APK Android

O app usa Capacitor. Copie `.env.mobile.example` para `.env.mobile`, defina `VITE_API_URL` com a URL pública da aplicação e gere o APK debug com `npm run android:apk`. O arquivo fica em `android/app/build/outputs/apk/debug/app-debug.apk`. É necessário Android SDK e Java 21 ou superior.

## Corretor de provas

Secretaria e professores podem abrir **Corretor de provas**, escolher uma associação de turma e disciplina, enviar o PDF da prova e cadastrar um gabarito de até 20 questões objetivas (A–E). O sistema gera quatro cartões de resposta por página A4, cada um com QR exclusivo que identifica a prova e o aluno. Corte nas linhas pontilhadas e envie o PDF ou imagens dos cartões preenchidos pela mesma tela. A leitura do QR identifica o aluno e a correção lança uma nota de 0 a 10 em **Notas**. Questões em branco contam como erradas; marcações múltiplas exigem revisar o cartão e digitalizá-lo novamente.

As permissões são validadas pela API em cada solicitação. O navegador nunca recebe `DATABASE_URL` ou credenciais de PostgreSQL.

## Estrutura

- `src/`: interface React e chamadas à API.
- `backend/app/`: API FastAPI, autenticação JWT e modelos SQLAlchemy.
- `.env.example`: configuração de desenvolvimento; não coloque os valores reais no repositório.

O projeto Neon **Sistema escola** está configurado localmente na branch de testes `Testes`. A API cria as tabelas do sistema na primeira inicialização sem remover outras tabelas existentes no banco. Para mudar de branch, atualize `DATABASE_URL` no `.env`.
