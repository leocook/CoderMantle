"""The optional memory adapter must only touch the synthetic home below."""

import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from codermantle import memory

PIN = "7e06519357777badd7a115d2014a7ef845904310"
CODEX = "episodic-memory@episodic-memory-dev"
CLAUDE = "episodic-memory@codermantle-memory"
SKIP = "EPISODIC_MEMORY_SKIP_SUMMARIES"
PARTS = ("cli", "dist", "agents", "skills", "prompts", "node_modules")


def write(p, val):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(val if isinstance(val, str) else json.dumps(val))


class MemoryTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        env = patch.dict(
            os.environ, {"HOME": str(self.home), "PATH": os.environ["PATH"]}, clear=True
        )
        env.start()
        self.addCleanup(env.stop)
        data = self.home / ".local/share/codermantle"
        self.layout = SimpleNamespace(
            home=self.home, data=data, alias=lambda _: data / "episodic-memory"
        )
        self.tree = data / "versions/memory/v1.6.0"
        self.record = dict(tag="v1.6.0", commit=PIN)
        self.codex = self.home / ".codex/plugins/cache/episodic-memory-dev/episodic-memory/1.6.0"
        self.claude = self.home / ".claude/plugins/cache/codermantle-memory/episodic-memory/1.6.0"
        self.settings = self.home / ".claude/settings.json"
        self.envfile = self.home / ".codex/.env"
        self.storage = self.home / ".config/superpowers"
        self.db = self.storage / "conversation-index/db.sqlite"
        write(self.envfile, "LOCAL_TEST=keep\n")
        write(
            self.settings,
            {
                "enabledPlugins": {CLAUDE: True},
                "env": {"LOCAL_TEST": "keep"},
                "permissions": {"allow": ["example"]},
            },
        )
        write(
            self.home / ".claude/plugins/installed_plugins.json",
            {
                "plugins": {
                    CLAUDE: [
                        {"gitCommitSha": PIN, "scope": "user", "installPath": str(self.claude)}
                    ]
                }
            },
        )
        write(
            self.home / ".codex/config.toml",
            f'[plugins."{CODEX}"]\nenabled = true\n[marketplaces.episodic-memory-dev]\nref = "{PIN}"\n',
        )
        for base in [self.tree, self.codex, self.claude]:
            for path in ("package.json", ".codex-plugin/plugin.json", ".claude-plugin/plugin.json"):
                write(
                    base / path, {"name": "episodic-memory", "version": "1.6.0", "dependencies": {}}
                )
            for path in ("hooks/hooks.json", ".mcp.json"):
                write(base / path, {})
        write(self.codex / ".git/HEAD", PIN + "\n")
        for sub in PARTS:
            (self.tree / sub).mkdir(exist_ok=True)
        for rel in (
            "cli/episodic-memory.js",
            "cli/mcp-server-wrapper.js",
            "skills/remembering-conversations/SKILL.md",
            "agents/search-conversations.md",
            "dist/mcp-server.js",
            "dist/embeddings.js",
        ):
            write(self.tree / rel, "demo")
        write(self.tree / "dist/sync-cli.js", "skipSummaries")
        write(self.tree / "dist/parser.js", "omp")
        write(self.tree / "dist/sync.js", SKIP)
        lock = Path(memory.__file__).with_name("npm-lock.json")
        shutil.copyfile(lock, self.tree / "package-lock.json")
        for dep in (
            "better-sqlite3",
            "sqlite-vec",
            "onnxruntime-node",
            "onnxruntime-common",
            "@huggingface/transformers",
        ):
            write(self.tree / "node_modules" / dep / "package.json", {"name": dep})

    def prepare(self):
        with (
            patch("codermantle.memory.runtime.probe"),
            patch("codermantle.memory.runtime.node", return_value=self.home / "bin/node"),
        ):
            memory.prepare(self.layout, self.tree, self.record)

    def targets(self, grant=False):
        with patch("codermantle.memory.node", return_value=self.home / "bin/node"):
            return memory.targets(self.layout, self.tree, self.record, grant)

    def test_plan_preserves_permissions_and_disables_summaries_without_writes(self):
        self.prepare()
        cfg = self.targets()
        self.assertFalse(self.db.exists())
        self.assertNotIn(SKIP, self.envfile.read_text())
        self.assertEqual(cfg[self.envfile], f"LOCAL_TEST=keep\n{SKIP}=1\n".encode())
        settings = json.loads(cfg[self.settings])
        self.assertEqual(settings["env"], {"LOCAL_TEST": "keep", SKIP: "1"})
        self.assertEqual(settings["permissions"]["allow"], ["example"])
        self.assertEqual(cfg[self.codex / "dist"].source, self.tree / "dist")
        self.assertEqual(cfg[self.claude / "dist"], self.layout.alias("memory") / "dist")
        allowed = json.loads(self.targets(True)[self.settings])["permissions"]["allow"]
        self.assertEqual(
            allowed,
            ["example"]
            + [
                "mcp__plugin_episodic-memory_episodic-memory__" + name
                for name in ("search", "read")
            ],
        )

    def test_conflicts_and_external_overrides_refused(self):
        self.prepare()
        with patch.dict(os.environ, {"EPISODIC_MEMORY_CONFIG_DIR": str(self.home / "other")}):
            with self.assertRaises(ValueError):
                self.targets()
        write(self.envfile, SKIP + "=0\n")
        with self.assertRaises(ValueError):
            self.targets()
        write(self.envfile, "")
        write(self.claude / "hooks/hooks.json", {"hooks": {"SessionStart": []}})
        with self.assertRaises(ValueError):
            self.targets()

    def test_changed_runtime_refused(self):
        self.prepare()
        write(self.tree / "dist/sync.js", SKIP + " altered")
        with self.assertRaises(ValueError):
            self.targets()

    def test_escaping_bin_link_refused_and_safe_shim_retained(self):
        binary = self.tree / "node_modules/demo/bin/tool"
        write(binary, "#!/bin/sh\necho ok\n")
        binary.chmod(0o755)
        link = self.tree / "node_modules/.bin/tool"
        link.parent.mkdir()
        link.symlink_to("../demo/bin/tool")
        self.prepare()
        self.assertFalse(link.is_symlink())
        self.assertEqual(subprocess.check_output([link], text=True).strip(), "ok")
        link.unlink()
        link.symlink_to(self.envfile)
        with self.assertRaises(ValueError):
            self.prepare()
        self.assertTrue(link.is_symlink())

    def test_probe_never_upgrades_original_database(self):
        self.db.parent.mkdir(parents=True)
        with sqlite3.connect(self.db) as conn:
            conn.execute("create table exchanges(harness text)")
        conn.close()
        baseline = self.db.read_bytes()

        def incompatible(*args, **kwargs):
            copy = Path(kwargs["env"]["EPISODIC_MEMORY_DB_PATH"])
            self.assertNotEqual(copy, self.db)
            with sqlite3.connect(copy) as conn:
                conn.execute("alter table exchanges add column breaking int")
            conn.close()
            return subprocess.CompletedProcess([], 0, "compatibility ok", "")

        with (
            patch("codermantle.memory.runtime.node", return_value=self.home / "bin/node"),
            patch("subprocess.run", side_effect=incompatible),
        ):
            with self.assertRaisesRegex(ValueError, "schema"):
                memory.prepare(self.layout, self.tree, self.record)
        self.assertEqual(baseline, self.db.read_bytes())

    @unittest.skipUnless(shutil.which("node"), "Node.js required")
    def test_worker_uses_archive_only_and_filters_hidden_text(self):
        module = Path(memory.__file__).parent.parent / "integrations/pi/worker.mjs"
        dist = self.layout.alias("memory") / "dist"
        write(dist.parent / "package.json", {"type": "module"})
        write(
            dist / "paths.js",
            f"""export const getSuperpowersDir=()=>{json.dumps(str(self.storage))};
export const getArchiveDir=()=>getSuperpowersDir()+'/conversation-archive';
export const getDbPath=()=>getSuperpowersDir()+'/conversation-index/db.sqlite';
export const getExcludedProjects=()=>[];
export const getConversationSourceDirs=()=>[];
""",
        )
        write(dist / "show.js", "export const formatConversationAsMarkdown = text => text")
        write(
            dist / "logging.js",
            "export function appendLogLine() {}\nexport function getSyncLockPath() {}",
        )
        write(
            dist / "file-lock.js",
            "export const acquireFileLock=()=>true;export function releaseFileLock(){}",
        )
        write(dist / "db.js", "export const initDatabase=()=>({close:()=>{}})")
        write(
            dist / "sync.js",
            """import fs from 'node:fs'
export const shouldSkipConversation=()=>false
export async function syncConversations(src,dest,opts) {
 if(!opts.skipSummaries||process.env.EPISODIC_MEMORY_SKIP_SUMMARIES!=='1')throw Error('summary')
 fs.cpSync(src,dest,{recursive:true})
 return {indexed:1,errors:[]}
}
""",
        )
        path = self.home / ".pi/agent/sessions/test/a.jsonl"
        write(
            path,
            "\n".join(
                map(
                    json.dumps,
                    [
                        {"type": "session", "id": "s"},
                        {
                            "type": "message",
                            "id": "1",
                            "message": {"role": "user", "content": "visible"},
                        },
                        {
                            "type": "message",
                            "id": "2",
                            "parentId": "1",
                            "message": {
                                "role": "assistant",
                                "content": [
                                    {"type": "thinking", "thinking": "private"},
                                    {"type": "text", "text": "answer"},
                                ],
                            },
                        },
                    ],
                )
            ),
        )
        subprocess.run(["node", module, "startup"], check=True)
        archived = self.storage / "conversation-archive/test/a.jsonl"
        self.assertIn("visible", archived.read_text())
        self.assertIn("answer", archived.read_text())
        self.assertNotIn("private", archived.read_text())
        forbidden = archived.parent / "link.jsonl"
        forbidden.symlink_to(path)
        for name in (path, forbidden, archived):
            result = subprocess.run(
                ["node", module, "read"],
                input=json.dumps({"path": str(name)}),
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode == 0, name == archived)
            self.assertNotIn("private", result.stdout)

    def test_refuse_plugin_mutation_while_syncing(self):
        self.prepare()
        lock = self.storage / "logs/episodic-memory-sync.lock"
        write(lock, "fixture")
        with self.assertRaisesRegex(ValueError, "sync"):
            self.targets()

    def test_stale_runtime_cannot_change_embedding_model(self):
        self.prepare()
        self.layout.alias("memory").symlink_to(self.tree)
        other = self.tree.parent / "old"
        shutil.copytree(self.tree, other)
        write(other / "dist/embeddings.js", "different model")
        rec = {**self.record, "digest": memory.seal(other)}
        with self.assertRaisesRegex(ValueError, "embedding"):
            memory.targets(self.layout, other, rec, False)

    def test_hook_trust_uses_matching_enabled_session_start_only(self):
        executable = self.home / "bin/codex"
        script = """#!/usr/bin/env python3
import json,sys
for line in sys.stdin:
    request=json.loads(line)
    if request['method']=='initialize':
        print(json.dumps({'id':request['id'],'result':{}}),flush=True)
    elif request['method']=='initialized':
        continue
    elif request['method']=='hooks/list':
        result={'data':[{'warnings':['episodic-memory'],'hooks':[
           {'pluginId':'unrelated','eventName':'sessionStart','trustStatus':'trusted','enabled':True},
           {'pluginId':'episodic-memory@episodic-memory-dev','eventName':'sessionStart','trustStatus':'STATUS','enabled':True},
        ]}]}
        print(json.dumps({'id':request['id'],'result':result}),flush=True)
    else:
        sys.exit(1)
"""
        with patch.dict(
            os.environ, {"PATH": str(executable.parent) + os.pathsep + os.environ["PATH"]}
        ):
            write(executable, script.replace("STATUS", "untrusted"))
            executable.chmod(0o755)
            with self.assertRaisesRegex(ValueError, "untrusted"):
                memory.native.check_hook(self.home)
            write(executable, script.replace("STATUS", "trusted"))
            memory.native.check_hook(self.home)

    def test_doctor_accepts_fresh_install_without_index_and_detects_modified_pi(self):
        self.prepare()
        self.layout.alias("memory").symlink_to(self.tree)
        fake_node = self.home / "bin/node"
        write(fake_node, "")
        for p, value in self.targets().items():
            p.parent.mkdir(parents=True, exist_ok=True)
            if isinstance(value, bytes):
                p.write_bytes(value)
            elif isinstance(value, Path):
                p.symlink_to(value)
            else:
                shutil.copytree(value.source, p)
        with (
            patch("codermantle.memory.node", return_value=fake_node),
            patch("codermantle.memory.runtime.probe"),
            patch("codermantle.memory.native.check_hook") as check_hook,
        ):
            memory.audit(self.layout, self.tree, self.record, doctor=True)
            check_hook.assert_called_once_with(self.home)
            self.assertFalse(self.db.exists())
            write(self.home / ".pi/agent/extensions/episodic-memory.ts", "changed")
            with self.assertRaisesRegex(ValueError, "adapter"):
                memory.audit(self.layout, self.tree, self.record)

    def test_cached_rollback_checks_current_schema_in_disposable_copy(self):
        self.prepare()
        self.layout.alias("memory").symlink_to(self.tree)
        other = self.tree.parent / "previous"
        shutil.copytree(self.tree, other)
        write(self.db, "simulated")
        with patch("codermantle.memory.runtime.probe", side_effect=ValueError("schema change")):
            with self.assertRaisesRegex(ValueError, "schema"):
                memory.targets(self.layout, other, self.record, False)
        self.assertEqual(self.db.read_text(), "simulated")

    def test_hook_probe_cannot_refresh_plugin_via_git(self):
        """Reproduce a client launching a Git fetch while answering hooks/list."""
        repo = self.home / "market"
        subprocess.run(["git", "init", "-q", "--bare", repo], check=True)
        executable = self.home / "bin/codex"
        write(
            executable,
            """#!/usr/bin/env python3
import json, subprocess, sys
from pathlib import Path
for line in sys.stdin:
    msg=json.loads(line)
    if "id" not in msg:
        continue
    result={}
    if msg["method"]=="hooks/list":
        subprocess.run(["git", "clone", "-q", Path("market").resolve().as_uri(), "refresh"])
        result={"data":[]}
    print(json.dumps({"id": msg["id"], "result": result}), flush=True)
""",
        )
        executable.chmod(0o755)
        with patch.dict(
            os.environ,
            {
                "PATH": str(executable.parent) + os.pathsep + os.environ["PATH"],
                "GIT_ALLOW_PROTOCOL": "file",
            },
        ):
            with self.assertRaisesRegex(ValueError, "missing or disabled"):
                memory.native.check_hook(self.home)
            self.assertFalse((self.home / "refresh").exists())
            self.assertEqual(os.environ["GIT_ALLOW_PROTOCOL"], "file")
