pragma solidity 0.4.26;
// negative: authorization with msg.sender; tx.origin is only stored, never used in a condition
contract TxOriginNeg {
    address owner;
    address public lastOrigin;
    constructor() public { owner = msg.sender; }
    function setOwner(address newOwner) public {
        require(msg.sender == owner);
        lastOrigin = tx.origin;
        owner = newOwner;
    }
}
