# MyAudioSources documentation storage

The existing dedicated Google Drive OAuth grant is reused. DocumentationStore
extends GoogleDriveStore and validates the configured app-managed MyAudioSources
folder before every operation. It does not add a gateway route or change the
existing JSON cache API. Documents are immutable by versioned filename; repeated
uploads of the same bytes are safe. A conflicting version fails without overwrite.

Documents live in the dedicated `MyAudioSources/Documentation` folder; its
distinct application property intentionally excludes it from the root-only JSON
cache cleanup. Each document stores a SHA-256 checksum, and the upload is
successful only after downloading and comparing the bytes and checking size.
No document bytes, OAuth secrets, file IDs, or private Drive links appear in logs.

## Verify live access

In GitHub Actions, choose **Private documentation Drive storage**, select main,
and run with operation **check**. The job must succeed and report
`authenticated_root_verified`. If OAuth has expired, renew the existing grant
using the established renewal procedure; never send credentials through chat.

## Upload a private DOCX from Windows

The repository is public. Do **not** commit private documents, place their
content in workflow inputs, or upload them as Actions artifacts. The existing
Drive OAuth secrets stay unchanged. For documents up to 60,000 bytes, stage
the base64 payload temporarily using the authenticated GitHub CLI. The two
encrypted repository secrets are each at most 40,000 characters.

Run these commands in PowerShell, changing the local path if necessary:

~~~powershell
$repo = "Akashiyamoka0705/MyAudioSources"
$file = "$HOME\Downloads\MyAudioSources_Development_Roadmap_v1.0.docx"
$bytes = [IO.File]::ReadAllBytes($file)
if ($bytes.Length -gt 60000 -or $bytes.Length -eq 0) { throw "Use the local CLI for larger files." }
$encoded = [Convert]::ToBase64String($bytes)
$n = [Math]::Min(40000, $encoded.Length)
$encoded.Substring(0, $n) | gh secret set DOCUMENT_DOCX_PART_1 --repo $repo
if ($LASTEXITCODE -ne 0) { throw "Secret staging failed" }
if ($encoded.Length -gt $n) {
    $encoded.Substring($n) | gh secret set DOCUMENT_DOCX_PART_2 --repo $repo
    if ($LASTEXITCODE -ne 0) { throw "Secret staging failed" }
} else {
    # Use whitespace as an empty second part; CLI strips it before decoding.
    " " | gh secret set DOCUMENT_DOCX_PART_2 --repo $repo
    if ($LASTEXITCODE -ne 0) { throw "Secret staging failed" }
}
Get-FileHash -Algorithm SHA256 $file
gh workflow run documentation-drive.yml --repo $repo --ref main -f operation=upload -f "filename=$([IO.Path]::GetFileName($file))"
~~~

Authenticate gh to the repository owner first if needed. Do not enable step
debugging. Wait for the workflow to complete successfully; compare the logged
size and checksum with the local file, then delete both temporary secrets:

~~~powershell
gh secret delete DOCUMENT_DOCX_PART_1 --repo $repo
gh secret delete DOCUMENT_DOCX_PART_2 --repo $repo
~~~

Use a unique versioned filename for each revision rather than overwriting an old
one. Do not stage more than one upload at once.

## Local CLI

If the existing four Drive OAuth environment variables are already configured
privately in a trusted local execution environment:

~~~sh
python scripts/drive_document.py check
python scripts/drive_document.py upload /path/to/Roadmap_v1.0.docx
python scripts/drive_document.py download Roadmap_v1.0.docx ./verified.docx
~~~

Local uploads accept up to 10 MiB. Downloads refuse to overwrite a local file.
The CLI returns nonzero on configuration, upload, readback, or integrity failure.
No automatic document deletion is provided.
