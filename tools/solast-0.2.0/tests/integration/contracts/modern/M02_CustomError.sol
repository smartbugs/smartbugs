// SPDX-License-Identifier: MIT
pragma solidity 0.8.4;
// feature: custom error declared at file level and used with revert (0.8.4)
error Rejected(uint256 code);
contract M02_CustomError {
    function check(uint256 x) public pure returns (uint256) {
        if (x == 0) revert Rejected(1);
        return x;
    }
}
