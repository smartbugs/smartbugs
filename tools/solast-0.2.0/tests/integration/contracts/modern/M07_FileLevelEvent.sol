// SPDX-License-Identifier: MIT
pragma solidity 0.8.22;
// feature: event declared at file level (0.8.22)
event Pinged(address indexed from);
contract M07_FileLevelEvent {
    function ping() public { emit Pinged(msg.sender); }
}
