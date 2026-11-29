// SPDX-License-Identifier: MIT
pragma solidity 0.8.25;
// feature: tstore/tload and mcopy in inline assembly (opcodes since 0.8.24; default EVM cancun since 0.8.25)
contract M08_TransientAssembly {
    function once() public returns (uint256 before) {
        assembly {
            before := tload(0)
            tstore(0, add(before, 1))
        }
    }
    function copy(bytes memory data) public pure returns (bytes memory out) {
        out = new bytes(data.length);
        assembly { mcopy(add(out, 32), add(data, 32), mload(data)) }
    }
}
