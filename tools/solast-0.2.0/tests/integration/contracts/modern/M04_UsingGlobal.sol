// SPDX-License-Identifier: MIT
pragma solidity 0.8.13;
// feature: file-level struct, free function and "using {f} for T global" (0.8.13)
struct Counter { uint256 value; }
function doubled(Counter memory c) pure returns (uint256) { return c.value * 2; }
using {doubled} for Counter global;
contract M04_UsingGlobal {
    function twice(uint256 v) public pure returns (uint256) {
        Counter memory c = Counter(v);
        return c.doubled();
    }
}
