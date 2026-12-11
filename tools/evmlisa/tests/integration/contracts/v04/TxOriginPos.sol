pragma solidity 0.4.26;
// positive: authorization with tx.origin (SWC-115)
contract TxOriginPos {
    address owner;
    constructor() public { owner = msg.sender; }
    function withdrawAll(address to) public {
        require(tx.origin == owner);
        to.transfer(address(this).balance);
    }
    function () public payable {}
}
