// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;
// clean: no external calls, no tx.origin, no block attributes
contract Clean {
    address owner;
    uint public counter;
    constructor() { owner = msg.sender; }
    function increment() public {
        require(msg.sender == owner);
        counter += 1;
    }
}
