pragma solidity 0.4.26;
// clean: no external calls, no tx.origin, no block attributes
contract Clean {
    address owner;
    uint public counter;
    constructor() public { owner = msg.sender; }
    function increment() public {
        require(msg.sender == owner);
        counter += 1;
    }
}
