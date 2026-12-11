#!/bin/sh
# Validates and normalizes ONE runtime bytecode for EVMLiSA; shared by do_runtime.sh and do_solidity.sh.
#
# Usage: prepare_bytecode.sh <input file> <output file> <name>
#   exit 0  <output file> contains "0x" + lowercase hex digits (what EVMLiSA's parser expects)
#   exit 2  no code (empty input, e.g. an interface)
#   exit 1  invalid input; an "EVMLISA_ERROR <name> ..." line has been printed
# Prints "EVMLISA_LINKED <name> <n>" if n unlinked library placeholders were replaced.
#
# Why: EVMLiSA's frontend (EVMFrontend.opcodesFromBytecode) reads the string two characters
# at a time from index 2 and matches lowercase opcodes. A missing "0x" shifts the decoding by
# one byte, a trailing LF usually crashes it (odd length), other whitespace or uppercase digits
# are decoded as unknown opcodes - all without an error message. So nothing is "repaired" by
# deleting characters: anything that is not whitespace, a 0x prefix or hex is rejected.

IN="$1"
OUT="$2"
NAME="$3"

# byte semantics for grep/sed ("." = one byte): placeholders may contain non-ASCII file names
export LC_ALL=C

# first line only: solc >= 0.5 appends "// $<hash>$ -> <file>:<Library>" lines after the code
HEX=$(head -n 1 "$IN" | tr -d '\r\n')

# Unlinked library: solc leaves a 40-byte placeholder where the 20-byte library address belongs
# (the operand of a PUSH20): "__<path>:<Library>___..." (solc 0.4.x, built from the source path,
# which may contain spaces) or "__$<34 hex digits>$__" (solc >= 0.5). Replacing it by the zero
# address keeps the instruction stream intact, so the contract can still be analysed; the parser
# reports it as an info. Done before whitespace is removed, so a path with spaces stays 40 bytes.
N=$(printf '%s' "$HEX" | grep -o '__.\{36\}__' | wc -l | tr -d ' ')
if [ "$N" -gt 0 ]; then
    HEX=$(printf '%s' "$HEX" | sed 's/__.\{36\}__/0000000000000000000000000000000000000000/g')
fi

# tolerated cosmetics: inner spaces/tabs and an optional 0x/0X prefix
HEX=$(printf '%s' "$HEX" | tr -d ' \t')
HEX="${HEX#0x}"
HEX="${HEX#0X}"
# no code left (interface, abstract contract, empty file): exit 2, the caller decides info or error
[ -z "$HEX" ] && exit 2

# two checks, two messages: non-hex = wrong file; odd length = a byte cut or a stray character
# (typically a trailing newline, which EVMLiSA would turn into an exception)
if [ -n "$(printf '%s' "$HEX" | tr -d '0-9a-fA-F')" ]; then
    echo "EVMLISA_ERROR $NAME invalid bytecode (not a hex string)"
    exit 1
fi
if [ $(( ${#HEX} % 2 )) -ne 0 ]; then
    echo "EVMLISA_ERROR $NAME invalid bytecode (odd number of hex digits)"
    exit 1
fi

# EVMLiSA matches lowercase opcodes and requires the 0x prefix
printf '0x%s' "$HEX" | tr 'A-F' 'a-f' > "$OUT" || {
    echo "EVMLISA_ERROR $NAME cannot write $OUT"
    exit 1
}
# only for bytecode that passed all checks: the parser never sees LINKED for a rejected contract
[ "$N" -gt 0 ] && echo "EVMLISA_LINKED $NAME $N"
exit 0
