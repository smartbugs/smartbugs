pragma solidity 0.4.26;
// negative: block.timestamp is only emitted in an event (LOG is not a sink of the checker)
contract RandomnessNeg {
    event Played(address player, uint time);
    function play() public {
        emit Played(msg.sender, block.timestamp);
    }
}
