"""Exercise only the output pipeline with a fake programmer; never ST-Link/UART."""
import os,subprocess,sys,tempfile,unittest
from pathlib import Path

class FlashOutputTests(unittest.TestCase):
    def run_pipeline(self,found=True,exit_code=0):
        root=Path(__file__).resolve().parents[2]
        line=next(x for x in (root/'tools/demo_flash.sh').read_text().splitlines() if x.startswith('if "$PROG"'))
        command=line[len('if '):-len('; then')]
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'fake_programmer'
            p.write_text('#!'+sys.executable+'\nimport sys\n'+("print('Download verified successfully')\n" if found else "print('verification failed')\n")+"sys.stdout.write('final status\\n' * 30000)\nsys.exit("+str(exit_code)+')\n')
            p.chmod(0o700)
            command=command.replace('/tmp/demo_flash.log',str(Path(td)/'flash.log'))
            return subprocess.run(['bash','-o','pipefail','-c',command],env=dict(os.environ,PROG=str(p),ELF='unused'),stdout=subprocess.DEVNULL,stderr=subprocess.PIPE).returncode
    def test_success_consumes_trailing_programmer_output(self):
        self.assertEqual(self.run_pipeline(),0)
    def test_missing_verification_is_failure(self):
        self.assertNotEqual(self.run_pipeline(False),0)
    def test_programmer_failure_cannot_be_hidden_by_success_text(self):
        self.assertNotEqual(self.run_pipeline(True,2),0)
