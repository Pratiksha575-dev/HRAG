# HRAG desktop client (Electron + React + Vite + Tailwind)

The client holds **no data, no secrets and no permission logic**. It only talks to the HRAG server over the LAN;
every access decision is made server-side. The JWT is kept in memory only (closing the app signs the user out).
The only thing stored on the client PC is `client-config.json` (server address + optional pinned certificate
fingerprint) in Electron's userData folder.

## Screens
| Tab | Who | Backed by |
|---|---|---|
| Chat (citations, RESTRICTED banner + "Request access", lists of shared files) | everyone | `/chat`, `/access-requests` |
| Documents (upload with default level, dept-only, paragraph-labelling helper; list grouped by project, plus "shared with you" files; delete) | everyone (server limits) | `/documents`, `/documents/shared`, `/org/tree`, `/projects` |
| Requests & grants, with a bell and count. Tabs: To decide | HOD, Director, HQ | `/access-requests?box=inbox`, `/cowork/requests`, `/notifications` |
| ... Co-working (managers) / Joint projects (employees) | all but HQ | `/joint-projects`, `/cowork/*` |
| ... My requests | all but HQ | `/access-requests?box=mine` |
| ... Grants (create / revoke) or Shared with me | everyone | `/grants`, `/grants/received` |
| Admin (org tree, users, clearance, projects) | HOD, Director, HQ | `/org/*`, `/projects` |
| Audit (filter by action/user) | HOD, Director, HQ | `GET /audit` (role-scoped: HQ all, Director branch, HOD dept) |

Click a source chip in a chat answer (or a file name in Documents) to open it in the source viewer; passages your role may not read are shown blurred. A sun/moon button in the sidebar switches the light/dark theme.

Hiding a tab is cosmetic; the server returns 403/404 regardless.

The labelling helper works on plain-text files (txt, md, csv, log): select text, click a label, and
`[[CONFIDENTIAL]] ... [[/CONFIDENTIAL]]` markers are inserted (they are stripped at indexing time). PDF/DOCX
get the file-level default only.

## Develop
```powershell
cd frontend
npm install
npm run dev                      # Vite on http://localhost:5173 (open in a browser, enter the server address)
$env:HRAG_DEV_URL="http://localhost:5173"; npm run electron   # same UI inside Electron
```
Type-check + production build: `npm run build` (output in `dist/`). Run the built app: `npm start`.

## Package a Windows installer
```powershell
npm run dist        # electron-builder -> frontend\release\HRAG Client Setup x.y.z.exe (NSIS)
```
(Needs internet once to fetch the Electron/NSIS binaries; the installer itself works offline.)

## HTTPS on the LAN (plan)
1. On the server create a certificate for its LAN name/IP (self-signed or from an internal CA), e.g.
   `New-SelfSignedCertificate -DnsName <server-name>,<server-ip> -CertStoreLocation Cert:\LocalMachine\My`,
   export it as PFX, convert to PEM (`openssl pkcs12 ...`).
2. Run uvicorn with `--ssl-keyfile key.pem --ssl-certfile cert.pem` (Phase 7 documents this as the Windows service).
3. In the client's first-launch screen enter `https://<server>:8000` and paste the certificate's SHA-256
   fingerprint. The Electron main process accepts a certificate **only if its fingerprint equals the pinned one**
   (see `certificate-error` in `electron/main.cjs`); any other certificate is rejected. With an internal CA
   installed in Windows' trust store no fingerprint is needed.
4. Set `HRAG_CORS_ORIGINS` on the server if you stop using `*` (the packaged app's origin is `file://`).

Verified (Electron 31, self-signed cert, uvicorn with --ssl-keyfile/--ssl-certfile): no pin and a wrong pin are
blocked, the correct pin connects. Get the fingerprint with
`openssl s_client -connect <server>:8000 </dev/null | openssl x509 -noout -fingerprint -sha256`
(the app accepts hex with or without colons).
