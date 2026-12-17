# class Parent:
#     def house(self):
#         print("it is my hoem")
# class Child(Parent):
#     def bike(self):
#         print("it's time to ride")
# obj=Child()
# obj.house()
# obj.bike()

# class Father:
#     def house(self):
#         print("Hello")
# class Mother(Father):
#     def bike(self):
#         print("bmw bike")
# class Child(Father,Mother):
#     pass
# obj=Child()
# obj.house()
# obj.bike()

# class Father:
#     def father_property(self):
#         print("Father has a car")

# class Mother:
#     def mother_property(self):
#         print("Mother has gold")

# class Child(Father, Mother):
#     pass

# obj = Child()

# obj.father_property()
# obj.mother_property()

class Player_one:
    def teamets(self):
        print("All are together")

class Player_two:
    def members(self):
        print("The game will start")

class Player_three(Player_one, Player_two):
    pass

obj = Player_three()

obj.teamets()
obj.members()