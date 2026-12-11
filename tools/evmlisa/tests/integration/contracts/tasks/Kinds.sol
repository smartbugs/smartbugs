pragma solidity 0.4.26;
// one contract in the three forms SmartBugs distinguishes by file extension (see README.md)
contract Kinds {
    address owner;
    uint public counter;
    constructor() public { owner = msg.sender; }
    function increment() public {
        require(msg.sender == owner);
        counter += 1;
    }
}
