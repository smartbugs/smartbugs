// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;
// negative: block.timestamp is only emitted in an event (LOG is not a sink of the checker)
contract RandomnessNeg {
    event Played(address player, uint time);
    function play() public {
        emit Played(msg.sender, block.timestamp);
    }
}
