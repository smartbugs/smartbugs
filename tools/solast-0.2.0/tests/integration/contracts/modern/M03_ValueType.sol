// SPDX-License-Identifier: MIT
pragma solidity 0.8.8;
// feature: user-defined value type with wrap/unwrap (0.8.8)
type Price is uint128;
contract M03_ValueType {
    Price public last;
    function set(uint128 raw) public { last = Price.wrap(raw); }
    function get() public view returns (uint128) { return Price.unwrap(last); }
}
