#include "PluginEditor.h"

VstAiDemoAudioProcessorEditor::VstAiDemoAudioProcessorEditor(VstAiDemoAudioProcessor& processor)
    : juce::AudioProcessorEditor(&processor),
      processorRef(processor)
{
    // Configure title label
    titleLabel.setText("Delay", juce::dontSendNotification);
    titleLabel.setJustificationType(juce::Justification::centred);
    titleLabel.setFont(juce::Font(22.0f, juce::Font::bold));
    addAndMakeVisible(titleLabel);

    // Configure rotary knob
    delayTimeSlider.setSliderStyle(juce::Slider::Rotary);
    delayTimeSlider.setTextBoxStyle(juce::Slider::TextBoxBelow, false, 80, 20);
    delayTimeSlider.setTextValueSuffix(" ms");
    addAndMakeVisible(delayTimeSlider);

    // Configure knob label
    knobLabel.setText("Delay Time", juce::dontSendNotification);
    knobLabel.setJustificationType(juce::Justification::centred);
    knobLabel.attachToComponent(&delayTimeSlider, false);
    addAndMakeVisible(knobLabel);

    // Attach slider to parameter (after slider is fully configured)
    delayTimeAttachment = std::make_unique<juce::AudioProcessorValueTreeState::SliderAttachment>(
        processorRef.apvts, "delayTime", delayTimeSlider);

    // setSize last to avoid resized() accessing uninitialised members
    setSize(300, 260);
}

void VstAiDemoAudioProcessorEditor::paint(juce::Graphics& g)
{
    g.fillAll(juce::Colour(40, 40, 50));
}

void VstAiDemoAudioProcessorEditor::resized()
{
    auto area = getLocalBounds().reduced(20);

    titleLabel.setBounds(area.removeFromTop(36));
    area.removeFromTop(24); // space for knobLabel (attached above slider)

    // Centre the knob
    const int knobSize = 150;
    auto knobArea = area.withSizeKeepingCentre(knobSize, knobSize + 30);
    delayTimeSlider.setBounds(knobArea);
}
