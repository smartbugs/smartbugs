// SPDX-License-Identifier: MIT
pragma solidity 0.8.24;
// negative: authorization with msg.sender; tx.origin is only stored, never used in a condition
contract TxOriginNeg {
    address owner;
    address public lastOrigin;
    constructor() { owner = msg.sender; }
    function setOwner(address newOwner) public {
        require(msg.sender == owner);
        lastOrigin = tx.origin;
        owner = newOwner;
    }
}
