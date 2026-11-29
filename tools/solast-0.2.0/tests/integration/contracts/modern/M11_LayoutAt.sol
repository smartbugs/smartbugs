// SPDX-License-Identifier: MIT
pragma solidity 0.8.29;
// feature: custom storage layout "layout at" (0.8.29)
contract M11_LayoutAt layout at 0x1234 {
    uint256 public value;
    function set(uint256 v) public { value = v; }
}
