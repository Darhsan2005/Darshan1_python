class Car:
    def __init__(self):
        self.brand="Lamborghini aventador"
        self.cost=8.70
        self.color="yellow"
    def start_engine(self):
        print(self.brand,"engine started")
    def start_gear(self):
        print(self.brand,"gear started")
    def accelerate(self):
        print(self.brand,"accelerating")
c1=Car()
print(c1.brand)
print(c1.cost)
print(c1.color)
c1.start_engine()
c1.start_gear()
c1.accelerate()