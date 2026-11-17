import subprocess, os, sys, re
ORIG = open('src/TwoFactorToken.sol').read()  # run from contracts/
MUTANTS = [
 ("E1 enroll without device signature check",
  "if (_hashTypedDataV4(structHash).recover(deviceSig) != authenticator_) revert BadSignature();", ""),
 ("E2 guardian/authenticator collision allowed at enroll",
  "if (guardian_ != address(0) && _collides(account, guardian_, authenticator_, backup_)) revert InvalidAuthenticator();", ""),
 ("E3 enroll does not consume its nonce",
  "nonces[account] = nonce + 1;\n        authenticatorOf[account] = authenticator_;", "authenticatorOf[account] = authenticator_;"),
 ("E4 enrolled account may re-enroll without a signature from its current device",
  "if (authenticatorOf[account] != address(0)) revert AlreadyEnrolled();", ""),
 ("E5 guardian set without device signature",
  "bytes32 structHash = keccak256(abi.encode(SET_GUARDIAN_TYPEHASH, account, newGuardian, nonce, deadline));\n        _authorize(account, structHash, nonce, deadline, sig);",
  "bytes32 structHash = keccak256(abi.encode(SET_GUARDIAN_TYPEHASH, account, newGuardian, nonce, deadline));"),
 ("E6 secureTransfer lock check removed (defense in depth: _authorize still reverts)",
  "if (authenticatorOf[from] == address(0)) revert Locked();\n        bytes32 structHash = keccak256(abi.encode(TRANSFER_TYPEHASH", "bytes32 structHash = keccak256(abi.encode(TRANSFER_TYPEHASH"),
]
only = sys.argv[1:]
for name, frm, to in MUTANTS:
    if only and not any(name.startswith(o) for o in only): continue
    n = ORIG.count(frm)
    if n != 1:
        print(f"{name}: pattern count {n}, skipped"); continue
    open('src/TwoFactorToken.sol','w').write(ORIG.replace(frm, to))
    env = dict(os.environ, FOUNDRY_INVARIANT_RUNS='32', FOUNDRY_DISABLE_NIGHTLY_WARNING='1')
    try:
        p = subprocess.run(['forge','test','--match-contract','EnrollmentTest|TwoFactorInvariantsTest','--match-test','test_|invariant_'],
                           capture_output=True, text=True, env=env, timeout=200)
        out = p.stdout + p.stderr
    except subprocess.TimeoutExpired:
        out = 'TIMEOUT'
    killed = ('FAIL' in out) or ('TIMEOUT' in out)
    names = sorted(set(re.findall(r'\[FAIL[^\]]*\] (\w+)', out)))
    print(('KILLED  ' if killed else 'SURVIVED'), name, ('by ' + ', '.join(names)[:200]) if killed else '')
    sys.stdout.flush()
open('src/TwoFactorToken.sol','w').write(ORIG)  # restore
