// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;
// positive: block.timestamp decides who wins (SWC-116 / SWC-120)
contract RandomnessPos {
    address public winner;
    function play() public {
        if (block.timestamp % 2 == 0) {
            winner = msg.sender;
        }
    }
}
