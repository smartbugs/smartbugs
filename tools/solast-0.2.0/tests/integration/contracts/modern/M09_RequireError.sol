// SPDX-License-Identifier: MIT
pragma solidity 0.8.27;
// feature: require with a custom error (0.8.26 via IR, legacy pipeline since 0.8.27)
error TooSmall(uint256 given, uint256 minimum);
contract M09_RequireError {
    uint256 public constant MIN = 10;
    function check(uint256 x) public pure returns (uint256) {
        require(x >= MIN, TooSmall(x, MIN));
        return x;
    }
}
