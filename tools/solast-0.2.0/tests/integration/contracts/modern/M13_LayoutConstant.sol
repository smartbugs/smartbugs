// SPDX-License-Identifier: MIT
pragma solidity 0.8.31;
// feature: constant state variable in the "layout at" base slot expression (0.8.31); last grammar change found in the changelog up to 0.8.37
uint256 constant BASE = 0x4000;
contract M13_LayoutConstant layout at BASE {
    uint256 public value;
    function set(uint256 v) public { value = v; }
}
