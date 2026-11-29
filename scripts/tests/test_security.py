import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT_DIR = Path(__file__).resolve().parents[2]
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src import editor, publish_select


class TestRepositoryAndPipelineSecurity(unittest.TestCase):
    def test_sensitive_files_are_ignored_by_git(self) -> None:
        if not (ROOT_DIR / ".git").exists():
            self.skipTest("Repositório Git ainda não inicializado na raiz.")

        sensitive_targets = [
            ".env",
            "client_secret.json",
            "token.json",
            "temp/segredo.txt",
            "output/video_teste.mp4",
        ]
        for rel in sensitive_targets:
            proc = subprocess.run(
                ["git", "check-ignore", "-q", rel],
                cwd=ROOT_DIR,
            )
            self.assertEqual(
                proc.returncode,
                0,
                f"Arquivo/caminho sensível não está ignorado pelo Git: {rel}",
            )

    def test_no_hardcoded_api_keys_or_oauth_secrets_in_code(self) -> None:
        patterns = [
            re.compile(r"AIza[0-9A-Za-z\-_]{20,}"),
            re.compile(r"GOCSPX-[0-9A-Za-z\-_]{10,}"),
            re.compile(r"(?i)(client_secret|api_key)\s*=\s*['\"][A-Za-z0-9_\-]{16,}['\"]"),
        ]
        scan_roots = [ROOT_DIR / "main.py", ROOT_DIR / "src", ROOT_DIR / "scripts"]
        files_to_scan: list[Path] = []
        for target in scan_roots:
            if target.is_file():
                files_to_scan.append(target)
            elif target.is_dir():
                for p in target.rglob("*.py"):
                    if p.resolve() == Path(__file__).resolve():
                        continue
                    files_to_scan.append(p)

        for py_file in files_to_scan:
            content = py_file.read_text(encoding="utf-8", errors="ignore")
            for pat in patterns:
                match = pat.search(content)
                self.assertIsNone(
                    match,
                    f"Possível segredo hardcoded encontrado em {py_file.relative_to(ROOT_DIR)}: {match.group(0) if match else ''}",
                )

    def test_ffmpeg_path_escaping_handles_special_chars(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            weird_path = Path(tmp) / "sub'dir:test" / "legenda:01'.ass"
            weird_path.parent.mkdir(parents=True, exist_ok=True)
            weird_path.write_text("[Script Info]\n", encoding="utf-8")

            escaped = editor._escape_ffmpeg_path(weird_path)
            self.assertNotIn("\\'", escaped.replace("\\'", ""))
            self.assertIn("\\:", escaped)

    def test_publish_select_rejects_invalid_and_out_of_range_indices(self) -> None:
        self.assertEqual(publish_select._parse_selection("0", 3), [])
        self.assertEqual(publish_select._parse_selection("-2,99", 3), [])
        self.assertEqual(publish_select._parse_selection("2-1", 3), [])
        self.assertEqual(publish_select._parse_selection("abc", 3), [])

    def test_sensitive_local_files_permissions_if_present(self) -> None:
        for fname in (".env", "client_secret.json", "token.json"):
            fpath = ROOT_DIR / fname
            if fpath.exists():
                mode = fpath.stat().st_mode & 0o777
                self.assertEqual(
                    mode & 0o004,
                    0,
                    f"{fname} está legível para outros usuários (modo {oct(mode)}); considere chmod 600.",
                )


if __name__ == "__main__":
    unittest.main(verbosity=2)
