// SPDX-License-Identifier: MIT
pragma solidity 0.8.19;
// feature: user-defined operator on a user-defined value type (0.8.19)
type Fixed is int256;
function add(Fixed a, Fixed b) pure returns (Fixed) { return Fixed.wrap(Fixed.unwrap(a) + Fixed.unwrap(b)); }
using {add as +} for Fixed global;
contract M06_UserOperator {
    function sum(int256 a, int256 b) public pure returns (int256) {
        return Fixed.unwrap(Fixed.wrap(a) + Fixed.wrap(b));
    }
}
