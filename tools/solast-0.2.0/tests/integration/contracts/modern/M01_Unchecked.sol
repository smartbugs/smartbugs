// SPDX-License-Identifier: MIT
pragma solidity 0.8.0;
// feature: unchecked block (0.8.0)
contract M01_Unchecked {
    uint256 public counter;
    function wrap() public {
        uint256 x = type(uint256).max;
        unchecked { counter = x + 1; }
    }
}
