// SPDX-License-Identifier: MIT
pragma solidity 0.8.28;
// feature: transient state variable (0.8.28)
contract M10_TransientState {
    uint256 transient entered;
    function guarded() public returns (uint256) {
        require(entered == 0);
        entered = 1;
        uint256 r = entered;
        entered = 0;
        return r;
    }
}
